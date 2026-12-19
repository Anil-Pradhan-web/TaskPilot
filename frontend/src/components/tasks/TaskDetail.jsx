import { useEffect, useRef, useState } from 'react';
import {
  X,
  User,
  Tag,
  Shield,
  Layers,
  HelpCircle,
  GitMerge,
  EyeOff,
  BarChart3,
  Link2,
  Calendar,
  Clock,
  AlertTriangle,
} from 'lucide-react';
import { getTaskDetail, updateTaskStatus, getApiErrorMessage, getWorkloadAnalytics } from '../../services/api';
import {
  TASK_STATUS_OPTIONS,
  getStatusOptionValue,
  isActiveStatus,
} from '../../constants/tasks';
import { getPlatformMeta } from '../../constants/platforms';
import { isWorkloadOverloaded } from '../../constants/workload';
import {
  getPlatformLabels,
  getTaskId,
  getTaskPlatforms,
  normalizeAssignee,
  resolveAssignee,
} from '../../utils/tasks';
import { formatDeadline } from '../../utils/date';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorMessage from '../common/ErrorMessage';
import Modal from '../common/Modal';
import useUserDirectory from '../../hooks/useUserDirectory';

export default function TaskDetail({ task, tasks = [], onClose, onTaskUpdated }) {
  const { usersByKey } = useUserDirectory();
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [savingStatus, setSavingStatus] = useState(false);
  const [workload, setWorkload] = useState(null);
  const detailRequestRef = useRef(0);

  const taskId = getTaskId(task);
  const data = detail || task;
  const rawAssignee = normalizeAssignee(data.assignee);
  const assignee = resolveAssignee(data.assignee, usersByKey);
  const platforms = getTaskPlatforms(data);
  const contextLinks = data.context_links || [];
  const quality = data.quality;
  const priority = data.priority;

  const loadDetail = async () => {
    if (!taskId) {
      setLoading(false);
      setLoadError('Task identifier is missing.');
      return;
    }
    const requestId = ++detailRequestRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await getTaskDetail(taskId);
      if (requestId !== detailRequestRef.current) return;
      setDetail(res.data || task);
    } catch (err) {
      if (requestId !== detailRequestRef.current) return;
      setLoadError(getApiErrorMessage(err));
    } finally {
      if (requestId === detailRequestRef.current) setLoading(false);
    }
  };

  useEffect(() => {
    loadDetail();
    return () => {
      detailRequestRef.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId]);

  useEffect(() => {
    if (!rawAssignee) {
      setWorkload(null);
      return undefined;
    }
    let cancelled = false;
    getWorkloadAnalytics()
      .then((res) => {
        if (cancelled) return;
        const developers = res?.data?.developers || [];
        const match = developers.find(
          (dev) => String(dev.assignee || '').toLowerCase() === rawAssignee.toLowerCase()
        );
        setWorkload(match || null);
      })
      .catch(() => {
        if (!cancelled) setWorkload(null);
      });
    return () => {
      cancelled = true;
    };
  }, [rawAssignee]);

  const fallbackAssigneeTasks = rawAssignee
    ? tasks.filter(
        (item) =>
          normalizeAssignee(item.assignee)?.toLowerCase() === rawAssignee.toLowerCase() &&
          isActiveStatus(item.status)
      )
    : [];
  const fallbackOpenCount = fallbackAssigneeTasks.length;
  const fallbackHours = fallbackAssigneeTasks.reduce(
    (sum, item) => sum + Number(item.estimated_hours || 1.0),
    0
  );
  const openTasksCount = workload?.open_tasks ?? fallbackOpenCount;
  const estimatedHours = workload?.estimated_hours ?? Math.round(fallbackHours * 10) / 10;
  const isOverloaded =
    Boolean(rawAssignee) &&
    (workload?.overloaded ?? isWorkloadOverloaded(openTasksCount, estimatedHours));

  const handleStatusChange = async (e) => {
    const newStatus = e.target.value;
    setSavingStatus(true);
    setActionError(null);
    try {
      await updateTaskStatus(taskId, newStatus);
      setDetail((prev) => ({ ...(prev || task), status: newStatus }));
      if (onTaskUpdated) {
        await onTaskUpdated();
      }
    } catch (err) {
      setActionError(getApiErrorMessage(err));
    } finally {
      setSavingStatus(false);
    }
  };

  return (
    <Modal
      onClose={onClose}
      labelledBy="task-detail-title"
      panelClassName="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-lg p-6 bg-[#0f172a] border border-[#1e293b] shadow-2xl flex flex-col justify-between"
    >
      <div>
        {/* Header */}
        <div className="mb-5 flex items-center justify-between border-b border-[#1e293b] pb-3.5">
          <div className="flex items-center gap-2">
            <div className="h-7 w-7 rounded bg-cyan-950/60 flex items-center justify-center border border-cyan-800/40">
              <Layers className="h-3.5 w-3.5 text-cyan-400" />
            </div>
            <h2
              id="task-detail-title"
              className="font-mono text-[10px] font-bold uppercase tracking-widest text-cyan-400"
            >
              TASK DETAILS
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white transition-colors cursor-pointer"
            title="Close Panel"
            aria-label="Close task details"
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>

        {loading && <LoadingSpinner label="Loading task details..." />}
        {!loading && loadError && (
          <ErrorMessage message={loadError} onRetry={() => loadDetail()} />
        )}

        {!loading && !loadError && (
          <div className="space-y-5">
            {actionError && (
              <div
                role="alert"
                className="flex items-start justify-between gap-2 rounded border border-rose-800/40 bg-rose-950/40 px-3 py-2.5 text-xs text-rose-200"
              >
                <span className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                  <span>Could not update status: {actionError}</span>
                </span>
                <button
                  type="button"
                  onClick={() => setActionError(null)}
                  className="rounded p-0.5 text-rose-300 hover:bg-rose-900/40 cursor-pointer"
                  aria-label="Dismiss status update error"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div>
              <h3 className="text-base font-bold text-white leading-tight">
                {data.title || `Task #${taskId || 'unknown'}`}
              </h3>
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {data.is_hidden && (
                  <span className="inline-flex items-center gap-1 rounded border border-amber-800/40 bg-amber-950/50 px-2 py-0.5 text-[9px] font-mono font-bold uppercase tracking-wide text-amber-400">
                    <EyeOff className="h-3 w-3" />
                    Hidden Work
                  </span>
                )}
                {(data.source_count || 0) > 1 && (
                  <span className="inline-flex items-center gap-1 rounded border border-cyan-800/40 bg-cyan-950/50 px-2 py-0.5 text-[9px] font-mono font-bold uppercase tracking-wide text-cyan-400">
                    <GitMerge className="h-3 w-3" />
                    {data.source_count} Signals Fused
                  </span>
                )}
                {platforms.map((platform) => {
                  const meta = getPlatformMeta(platform);
                  return (
                    <span
                      key={platform}
                      className="rounded border px-2 py-0.5 text-[9px] font-mono font-medium uppercase tracking-wide"
                      style={{ background: meta.bg, color: meta.color, borderColor: meta.border }}
                    >
                      {meta.label}
                    </span>
                  );
                })}
              </div>
              {data.description && (
                <p className="mt-2.5 text-xs text-slate-300 leading-relaxed bg-[#090d16] border border-[#1e293b] p-3 rounded">
                  {data.description}
                </p>
              )}
            </div>

            <div className="space-y-4">
              <h4 className="text-[11px] font-mono font-bold uppercase tracking-wider text-slate-400">
                Attributes
              </h4>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="rounded bg-[#090d16] border border-[#1e293b] p-2.5">
                  <div className="flex items-center justify-between text-[10px] font-mono font-medium text-slate-400">
                    <span className="flex items-center gap-1.5">
                      <Shield className="h-3.5 w-3.5 text-cyan-400" />
                      <span>Status</span>
                    </span>
                    {savingStatus && <span className="text-[9px] text-cyan-400">SAVING...</span>}
                  </div>
                  <select
                    value={getStatusOptionValue(data.status)}
                    onChange={handleStatusChange}
                    disabled={savingStatus}
                    aria-label="Task status"
                    className="mt-1 w-full rounded bg-[#0f172a] border border-[#1e293b] focus:border-cyan-400 px-2 py-1 text-xs font-semibold text-white outline-none cursor-pointer"
                  >
                    {TASK_STATUS_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="rounded bg-[#090d16] border border-[#1e293b] p-2.5">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-medium text-slate-400">
                    <Layers className="h-3.5 w-3.5 text-cyan-400" />
                    <span>Type</span>
                  </div>
                  <p className="mt-1 text-xs font-semibold text-white capitalize">
                    {data.type || data.task_type || '—'}
                  </p>
                </div>

                <div className="rounded bg-[#090d16] border border-[#1e293b] p-2.5">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-medium text-slate-400">
                    <Tag className="h-3.5 w-3.5 text-cyan-400" />
                    <span>Source Stream</span>
                  </div>
                  <p className="mt-1 text-xs font-semibold text-white uppercase">
                    {getPlatformLabels(data).join(' + ') || 'MANUAL'}
                  </p>
                </div>

                <div className="rounded bg-[#090d16] border border-[#1e293b] p-2.5">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-medium text-slate-400">
                    <User className="h-3.5 w-3.5 text-cyan-400" />
                    <span>Assignee</span>
                  </div>
                  <div className="mt-1 flex items-center gap-1.5">
                    <span
                      className={`flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded-full font-mono text-[8px] font-bold uppercase ${
                        assignee.unassigned
                          ? 'bg-slate-800 text-slate-500 border border-slate-700'
                          : 'bg-cyan-400 text-slate-900'
                      }`}
                    >
                      {assignee.initials}
                    </span>
                    <span className="text-xs font-semibold text-white truncate">{assignee.name}</span>
                    {isOverloaded && (
                      <span
                        className="h-2 w-2 shrink-0 rounded-full bg-rose-500 animate-pulse"
                        title={`Overloaded Queue (${openTasksCount} active tasks, ~${estimatedHours}h)`}
                      />
                    )}
                  </div>
                  {rawAssignee && (
                    <span
                      className={`text-[8px] font-mono font-bold uppercase tracking-wider mt-1 block ${
                        isOverloaded ? 'text-rose-400' : 'text-slate-500'
                      }`}
                    >
                      {isOverloaded ? 'Overloaded' : 'Available'} · {openTasksCount} active task
                      {openTasksCount === 1 ? '' : 's'} · {Number(estimatedHours || 0).toFixed(1)}h
                    </span>
                  )}
                </div>

                <div className="rounded bg-[#090d16] border border-[#1e293b] p-2.5">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-medium text-slate-400">
                    <Calendar className="h-3.5 w-3.5 text-cyan-400" />
                    <span>Deadline</span>
                  </div>
                  <p className="mt-1 text-xs font-semibold text-white">
                    {formatDeadline(data.deadline) || '—'}
                  </p>
                </div>

                <div className="rounded bg-[#090d16] border border-[#1e293b] p-2.5">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-medium text-slate-400">
                    <Clock className="h-3.5 w-3.5 text-cyan-400" />
                    <span>Estimated Effort</span>
                  </div>
                  <p className="mt-1 text-xs font-semibold text-white">
                    {data.estimated_hours !== null && data.estimated_hours !== undefined
                      ? `${Number(data.estimated_hours).toFixed(1).replace(/\.0$/, '')}h`
                      : '—'}
                  </p>
                </div>
              </div>

              {data.agent_summary && (
                <div className="rounded bg-cyan-950/20 border border-cyan-800/30 p-3">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-bold uppercase tracking-wider text-cyan-400">
                    <HelpCircle className="h-3.5 w-3.5" />
                    Summary
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-slate-300">{data.agent_summary}</p>
                </div>
              )}

              {priority && (
                <div className="rounded bg-[#090d16] border border-[#1e293b] p-3.5 space-y-3">
                  <div className="flex items-center justify-between border-b border-[#1e293b] pb-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-cyan-400 font-mono">
                      <BarChart3 className="h-4 w-4" />
                      <span>Priority Breakdown</span>
                    </div>
                    <span className="rounded bg-cyan-950/60 border border-cyan-800/40 px-2 py-0.5 text-[10px] font-mono font-bold text-cyan-300">
                      Rank #{priority.rank} (Score: {priority.overall_score})
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[10px] text-slate-400 font-mono">
                    {[
                      ['Severity Score', priority.severity_score],
                      ['Deadline', priority.deadline_score],
                      ['Prod Impact', priority.production_impact_score],
                      ['Cust Impact', priority.customer_impact_score],
                      ['Dependency', priority.dependency_score],
                      ['Blocker Score', priority.blocker_score],
                      ['Business Impact', priority.business_impact_score],
                      ['Quality Factor', priority.quality_factor_score],
                    ].map(([label, value]) => (
                      <div
                        key={label}
                        className="flex justify-between border-b border-[#1e293b]/60 pb-1"
                      >
                        <span>{label}:</span>
                        <span className="font-semibold text-slate-200">
                          {value !== null && value !== undefined ? value : '—'}
                        </span>
                      </div>
                    ))}
                  </div>

                  <p className="text-[11px] leading-relaxed text-slate-300 bg-[#0d121d] p-2.5 rounded border border-[#1e293b] mt-2">
                    <span className="font-mono text-cyan-400 font-semibold">Signal Rationale: </span>
                    {priority.explanation}
                  </p>
                </div>
              )}

              {quality && (
                <div className="rounded bg-[#090d16] border border-[#1e293b] p-3.5 space-y-3">
                  <div className="flex items-center justify-between border-b border-[#1e293b] pb-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-400 font-mono">
                      <Shield className="h-4 w-4" />
                      <span>Quality Breakdown</span>
                    </div>
                    <span className="rounded bg-emerald-950/60 border border-emerald-800/40 px-2 py-0.5 text-[10px] font-mono font-bold text-emerald-300">
                      {quality.overall_score}% ({quality.actionability})
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[10px] text-slate-400 font-mono border-b border-[#1e293b] pb-2.5">
                    {[
                      ['Clear Title', quality.clear_title_score],
                      ['Severity Info', quality.severity_score],
                      ['Repro Steps', quality.reproduction_steps_score],
                      ['Logs / Traces', quality.error_logs_score],
                      ['Environment', quality.environment_score],
                      ['Expected Behavior', quality.expected_behavior_score],
                    ].map(([label, value]) => (
                      <div
                        key={label}
                        className="flex justify-between border-b border-[#1e293b]/60 pb-1"
                      >
                        <span>{label}:</span>
                        <span className="font-semibold text-slate-200">
                          {value !== null && value !== undefined ? `${value}%` : '—'}
                        </span>
                      </div>
                    ))}
                  </div>

                  {quality.missing_info && quality.missing_info.length > 0 && (
                    <div className="space-y-1">
                      <span className="text-[10px] font-mono font-bold uppercase tracking-wider text-rose-400 block">
                        Missing Information Checklist
                      </span>
                      <ul className="list-disc pl-4 text-[11px] leading-relaxed text-slate-300">
                        {quality.missing_info.map((item, i) => (
                          <li key={i}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {quality.clarification_questions && quality.clarification_questions.length > 0 && (
                    <div className="space-y-1 bg-amber-950/20 border border-amber-800/30 p-2.5 rounded">
                      <span className="text-[10px] font-mono font-bold uppercase tracking-wider text-amber-400 block">
                        Clarification Questions
                      </span>
                      <ul className="list-decimal pl-4 text-[11px] leading-relaxed text-slate-300">
                        {quality.clarification_questions.map((question, i) => (
                          <li key={i}>{question}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              {contextLinks.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono font-bold uppercase tracking-wider text-slate-400">
                    <Link2 className="h-3.5 w-3.5" />
                    Source Evidence / Context Links
                  </div>
                  <div className="space-y-2">
                    {contextLinks.map((ctx, i) => (
                      <div key={i} className="rounded border border-[#1e293b] bg-[#090d16] p-2.5">
                        <div className="mb-1 flex items-center justify-between gap-2">
                          <span className="rounded bg-cyan-950/60 px-1.5 py-0.2 text-[9px] font-mono font-bold uppercase text-cyan-400 border border-cyan-800/30">
                            {ctx.source}
                          </span>
                          <span className="text-[9px] font-mono uppercase text-slate-500">
                            {ctx.link_type}
                          </span>
                        </div>
                        <p className="text-xs font-semibold text-slate-200">
                          {ctx.title || 'Untitled source event'}
                        </p>
                        {ctx.content && (
                          <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                            {ctx.content}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="border-t border-[#1e293b] pt-4 mt-5 flex justify-end">
        <button
          type="button"
          onClick={onClose}
          className="rounded px-4 py-1.5 text-xs font-semibold text-white bg-[#1e293b] hover:bg-slate-700 transition-colors cursor-pointer"
        >
          Close Panel
        </button>
      </div>
    </Modal>
  );
}
