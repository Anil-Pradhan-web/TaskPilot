import uuid

from agents.agent_3_fusion_agent import FusionAgent
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskCandidate, TaskContextLink


class FusionService:
    """Stage 3 service: deterministic TF-IDF + entity clustering into MasterTasks."""

    def __init__(self, db):
        self.db = db
        self.agent = FusionAgent()

    def fuse_all(self, commit: bool = True):
        self.db.query(PriorityScore).delete(synchronize_session=False)
        self.db.query(QualityReport).delete(synchronize_session=False)
        self.db.query(TaskContextLink).delete(synchronize_session=False)
        self.db.query(MasterTask).delete(synchronize_session=False)
        self.db.flush()

        candidates = self.db.query(TaskCandidate).all()
        events = self.db.query(SourceEvent).all()
        event_map = {e.id: e for e in events}

        # Pre-fit TF-IDF corpus across all candidates for accurate term weighting
        candidate_dicts = [
            self._candidate_dict(
                c,
                event_map[c.source_event_id].source if c.source_event_id in event_map else None,
            )
            for c in candidates
        ]
        self.agent.fit_corpus(candidate_dicts)

        clusters = []
        merged_count = 0

        for candidate in candidates:
            cand_source = (
                event_map[candidate.source_event_id].source
                if (candidate.source_event_id and candidate.source_event_id in event_map)
                else None
            )
            cand_dict = self._candidate_dict(candidate, cand_source)
            best_match = None
            best_conf = 0.0
            best_result = None

            for cluster in clusters:
                threshold = 0.48
                cand_assignee = candidate.assignee
                clust_assignee = cluster.get("assignee")
                if cand_assignee and clust_assignee and cand_assignee.strip().lower() != clust_assignee.strip().lower():
                    threshold += 0.10

                cand_deadline = candidate.deadline
                clust_deadline = cluster.get("deadline")
                if cand_deadline and clust_deadline and cand_deadline != clust_deadline:
                    threshold += 0.08

                result = self.agent.check_duplicate(cand_dict, self._cluster_dict(cluster))
                conf = float(result.get("confidence", 0.0))
                if result.get("is_duplicate") and conf >= threshold and conf > best_conf:
                    best_match = cluster
                    best_conf = conf
                    best_result = result

            if best_match is not None:
                best_match["title"] = best_result.get("merged_title") or best_match["title"]
                # Keep longest raw description unpolluted for future comparisons
                cand_desc = (candidate.description or "").strip()
                if len(cand_desc) > len(best_match["base_description"]):
                    best_match["base_description"] = cand_desc
                best_match["evidence"].append((cand_source or "signal", candidate.title))
                best_match["artifact_refs"] = list(
                    dict.fromkeys(best_match["artifact_refs"] + (candidate.artifact_refs or []))
                )
                best_match["candidates"].append((candidate, best_conf))
                best_match["urgency"] = self._max_urgency(best_match.get("urgency"), candidate.urgency)
                best_match["assignee"] = best_match.get("assignee") or candidate.assignee
                best_match["deadline"] = best_match.get("deadline") or candidate.deadline
                best_match["estimated_hours"] = max(
                    best_match["estimated_hours"],
                    float(candidate.estimated_hours or 1.0),
                )
                best_match["task_type"] = self._prefer_type(best_match["task_type"], candidate.task_type)
                merged_count += 1
            else:
                clusters.append(
                    {
                        "title": candidate.title,
                        "base_description": (candidate.description or "").strip(),
                        "evidence": [(cand_source or "signal", candidate.title)],
                        "task_type": candidate.task_type,
                        "assignee": candidate.assignee,
                        "deadline": candidate.deadline,
                        "urgency": candidate.urgency,
                        "source_platform": cand_source,
                        "estimated_hours": float(candidate.estimated_hours or 1.0),
                        "artifact_refs": list(candidate.artifact_refs or []),
                        "candidates": [(candidate, 1.0)],
                    }
                )

        for cluster in clusters:
            statuses = [c.status or "open" for c, _ in cluster["candidates"]]
            if all(s == "done" for s in statuses):
                final_status = "done"
            elif any(s == "blocked" for s in statuses):
                final_status = "blocked"
            elif any(s == "in_progress" for s in statuses):
                final_status = "in_progress"
            else:
                final_status = "open"

            final_desc = self.agent.format_merged_description(
                cluster["base_description"],
                cluster["evidence"],
            )
            master = MasterTask(
                id=str(uuid.uuid4()),
                title=cluster["title"],
                description=final_desc,
                task_type=cluster["task_type"],
                status=final_status,
                assignee=cluster["assignee"],
                deadline=cluster["deadline"],
                urgency=cluster["urgency"],
                source_count=len(cluster["candidates"]),
                estimated_hours=round(cluster["estimated_hours"], 2),
                fusion_run_id="deterministic",
            )
            self.db.add(master)
            self.db.flush()

            seen_events: set[str] = set()
            for idx, (candidate, sim_score) in enumerate(cluster["candidates"]):
                if not candidate.source_event_id or candidate.source_event_id in seen_events:
                    continue
                seen_events.add(candidate.source_event_id)
                self.db.add(
                    TaskContextLink(
                        id=str(uuid.uuid4()),
                        master_task_id=master.id,
                        source_event_id=candidate.source_event_id,
                        link_type="origin" if idx == 0 else "related",
                        similarity_score=round(float(sim_score), 3),
                    )
                )

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return {
            "input_candidates": len(candidates),
            "master_tasks": len(clusters),
            "duplicates_merged": merged_count,
        }

    def _candidate_dict(self, candidate, source_platform=None):
        return {
            "title": candidate.title,
            "description": candidate.description or "",
            "assignee": candidate.assignee,
            "source_platform": source_platform,
            "deadline": candidate.deadline,
            "artifact_refs": candidate.artifact_refs or [],
        }

    def _cluster_dict(self, cluster):
        return {
            "title": cluster["title"],
            "description": cluster.get("base_description") or "",
            "assignee": cluster.get("assignee"),
            "source_platform": cluster.get("source_platform"),
            "deadline": cluster.get("deadline"),
            "artifact_refs": cluster.get("artifact_refs") or [],
        }

    def _prefer_type(self, current: str | None, new: str | None) -> str | None:
        rank = {
            "incident": 8,
            "security": 7,
            "bug": 6,
            "feature": 5,
            "review": 4,
            "technical_debt": 3,
            "documentation": 2,
            "request": 1,
        }
        return new if rank.get(new or "", 0) > rank.get(current or "", 0) else current

    def _max_urgency(self, current, new):
        order = {"low": 1, "medium": 2, "high": 3, "critical": 4}
        return new if order.get(new or "medium", 2) > order.get(current or "medium", 2) else current
