import math
import re
from collections import Counter
from difflib import SequenceMatcher


STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "are", "was", "were",
    "have", "has", "had", "will", "can", "could", "would", "should", "need",
    "needs", "into", "onto", "about", "been", "being", "they", "them", "their",
    "there", "here", "when", "where", "what", "which", "who", "how", "why",
    "all", "any", "but", "not", "our", "your", "you", "since", "before",
    "after", "during", "getting", "trying", "using", "reports", "report",
    "issue", "task", "work", "please", "team", "today", "eod",
    "to", "is", "on", "in", "at", "of", "by", "or", "as", "an", "it", "we", "no",
    "fix", "resolve", "investigate", "alert",
}

SYNONYM_MAP = {
    "auth": "authentication",
    "cert": "certificate",
    "certs": "certificate",
    "failure": "fail",
    "failing": "fail",
    "failed": "fail",
    "error": "fail",
    "broken": "fail",
    "exhaust": "exhaustion",
    "spik": "spike",
}


def _normalize_token(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        token = token[:-3] + "y"
    elif len(token) > 4 and token.endswith("ing"):
        token = token[:-3]
    elif len(token) > 4 and token.endswith("ed"):
        token = token[:-2]
    elif len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        token = token[:-1]
    return SYNONYM_MAP.get(token, token)


def _tokenize(text: str) -> list[str]:
    raw = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())
    tokens = []
    for tok in raw:
        if len(tok) <= 1 or tok in STOPWORDS:
            continue
        norm = _normalize_token(tok)
        if norm not in STOPWORDS:
            tokens.append(norm)
    return tokens


def _extract_entities(task: dict) -> set[str]:
    entities = {str(r).upper() for r in (task.get("artifact_refs") or []) if r}
    combined = f"{task.get('title', '')} {task.get('description', '')}"
    for m in re.findall(r"\b(?:PR\s*#?\d+|PROJ-\d+|INC-\d+|JIRA-\d+|CVE-\d{4}-\d+)\b", combined, flags=re.I):
        entities.add(re.sub(r"\s+", "", m.upper()))
    for num in re.findall(r"#(\d{2,5})\b", combined):
        entities.add(f"PR#{num}")
    return entities


class FusionAgent:
    """Stage 3: Deterministic TF-IDF + Entity-Graph duplicate clustering (zero LLM)."""

    def __init__(self):
        self._idf: dict[str, float] = {}
        self._doc_count: int = 0

    def fit_corpus(self, tasks: list[dict]):
        """Compute IDF weights across all task candidates in the workspace."""
        df: Counter[str] = Counter()
        docs = [self._task_tokens(t) for t in tasks]
        self._doc_count = len(docs)
        for tokens in docs:
            for tok in set(tokens):
                df[tok] += 1
        n = max(self._doc_count, 1)
        self._idf = {
            tok: math.log((n + 1) / (count + 1)) + 1.0
            for tok, count in df.items()
        }

    def _task_tokens(self, task: dict) -> list[str]:
        title_toks = _tokenize(task.get("title", ""))
        desc_toks = _tokenize(task.get("description", ""))
        return title_toks + desc_toks

    def _tfidf_cosine(self, tokens_a: list[str], tokens_b: list[str]) -> float:
        if not tokens_a or not tokens_b:
            return 0.0
        tf_a = Counter(tokens_a)
        tf_b = Counter(tokens_b)
        vocab = set(tf_a) | set(tf_b)

        def weight(tok: str, tf: Counter[str]) -> float:
            if tok not in tf:
                return 0.0
            idf = self._idf.get(tok, 1.4 if (tok in tf_a and tok in tf_b) else 1.2)
            return (1.0 + math.log(tf[tok])) * idf

        dot = 0.0
        norm_a = 0.0
        norm_b = 0.0
        for tok in vocab:
            wa = weight(tok, tf_a)
            wb = weight(tok, tf_b)
            dot += wa * wb
            norm_a += wa * wa
            norm_b += wb * wb
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))

    def check_duplicate(self, task_a: dict, task_b: dict) -> dict:
        title_a = (task_a.get("title") or "").strip()
        title_b = (task_b.get("title") or "").strip()
        desc_a = (task_a.get("description") or "").strip()
        desc_b = (task_b.get("description") or "").strip()

        tokens_a = self._task_tokens(task_a)
        tokens_b = self._task_tokens(task_b)
        tfidf_sim = self._tfidf_cosine(tokens_a, tokens_b)

        title_toks_a = set(_tokenize(title_a))
        title_toks_b = set(_tokenize(title_b))
        title_jaccard = len(title_toks_a & title_toks_b) / max(len(title_toks_a | title_toks_b), 1)
        title_seq = SequenceMatcher(None, title_a.lower(), title_b.lower()).ratio()

        content_set_a = set(tokens_a)
        content_set_b = set(tokens_b)
        intersection = len(content_set_a & content_set_b)
        content_jaccard = intersection / max(len(content_set_a | content_set_b), 1)
        content_overlap = intersection / max(min(len(content_set_a), len(content_set_b)), 1)

        # Shared artifact references (e.g., PR#212, PROJ-1001, INC-003)
        entities_a = _extract_entities(task_a)
        entities_b = _extract_entities(task_b)
        shared_entities = entities_a & entities_b
        entity_bonus = 0.20 if shared_entities else 0.0

        confidence = (
            0.45 * tfidf_sim
            + 0.20 * max(title_seq, title_jaccard)
            + 0.15 * content_jaccard
            + 0.25 * content_overlap
            + entity_bonus
        )

        # Contextual adjustments
        assignee_a = task_a.get("assignee")
        assignee_b = task_b.get("assignee")
        if assignee_a and assignee_b and assignee_a.strip().lower() != assignee_b.strip().lower():
            confidence -= 0.08

        deadline_a = task_a.get("deadline")
        deadline_b = task_b.get("deadline")
        if deadline_a and deadline_b and deadline_a != deadline_b:
            confidence -= 0.06

        if title_seq > 0.85:
            confidence += 0.10
        elif title_seq > 0.72:
            confidence += 0.05

        confidence = round(max(0.0, min(1.0, confidence)), 3)
        duplicate = confidence >= 0.48

        merged_title = title_a if len(title_a) >= len(title_b) else title_b
        platform_a = task_a.get("source_platform") or "source_a"
        platform_b = task_b.get("source_platform") or "source_b"
        merged_desc = self.format_merged_description(
            base_desc=desc_a if len(desc_a) >= len(desc_b) else desc_b,
            evidence=[(platform_a, title_a), (platform_b, title_b)],
        )

        return {
            "is_duplicate": duplicate,
            "confidence": confidence,
            "merged_title": merged_title,
            "merged_description": merged_desc,
            "shared_entities": sorted(shared_entities),
        }

    @staticmethod
    def format_merged_description(base_desc: str, evidence: list[tuple[str, str]]) -> str:
        clean_base = (base_desc or "").strip()
        if len(evidence) <= 1:
            return clean_base[:1800]
        seen = set()
        lines = []
        for platform, title in evidence:
            key = (platform.lower(), title.strip().lower())
            if key in seen or not title.strip():
                continue
            seen.add(key)
            lines.append(f"* **{platform.upper()}:** {title.strip()}")
        if len(lines) <= 1:
            return clean_base[:1800]
        formatted = (
            f"### Unified Task Overview\n{clean_base}\n\n"
            f"---\n### Fused Source Signals\n" + "\n".join(lines)
        )
        return formatted[:1800]

    def search_tasks(self, query: str, tasks: list[dict], top_k: int = 3) -> list[tuple[dict, float]]:
        """Rank tasks deterministically against a plain-English query using corpus TF-IDF cosine + phrase overlap."""
        if not tasks or not (query or "").strip():
            return []
        if self._doc_count == 0:
            self.fit_corpus(tasks)

        q_clean = re.sub(r'[?"\'`]+', " ", query.lower()).strip()
        q_tokens = _tokenize(q_clean)
        scored: list[tuple[dict, float]] = []

        for task in tasks:
            title = (task.get("title") or "").strip()
            desc = (task.get("description") or "").strip()
            if not title and not desc:
                continue
            t_tokens = self._task_tokens(task)
            cosine = self._tfidf_cosine(q_tokens, t_tokens) if q_tokens else 0.0
            title_lower = title.lower()
            desc_lower = desc.lower()
            phrase_boost = 0.0
            if q_clean and (q_clean in title_lower or title_lower in q_clean):
                phrase_boost = 0.45
            elif q_clean and q_clean in desc_lower:
                phrase_boost = 0.25

            score = min(1.0, cosine + phrase_boost)
            if score >= 0.10:
                scored.append((task, round(score, 4)))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]
