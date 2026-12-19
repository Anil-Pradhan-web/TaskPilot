import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Sparkles, X } from 'lucide-react';
import { getRankedTasks, getApiErrorMessage } from '../services/api';
import { usePipeline } from '../context/PipelineContext';
import PriorityList from '../components/priority/PriorityList';
import LoadingSpinner from '../components/common/LoadingSpinner';
import ErrorMessage from '../components/common/ErrorMessage';
import RefreshErrorBanner from '../components/common/RefreshErrorBanner';
import Modal from '../components/common/Modal';
import useUserDirectory from '../hooks/useUserDirectory';
import {
  PRIORITY_BAND_LIST,
  getPriorityBand,
  getTaskPriorityScore,
} from '../constants/priority';
import { isActiveStatus } from '../constants/tasks';
import { getPlatformMeta } from '../constants/platforms';
import {
  getTaskId,
  getTaskPlatforms,
  getTaskShortId,
  resolveAssignee,
} from '../utils/tasks';

export default function Priority() {
  const { completionTick } = usePipeline();
  const handledTickRef = useRef(completionTick);
  const requestIdRef = useRef(0);
  const hasLoadedRef = useRef(false);
  const { usersByKey } = useUserDirectory();
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshError, setRefreshError] = useState(null);
  const [selectedTask, setSelectedTask] = useState(null);

  const loadTasks = async (showSpinner = true) => {
    const requestId = ++requestIdRef.current;
    if (showSpinner) setLoading(true);
    setError(null);
    try {
      const res = await getRankedTasks();
      if (requestId !== requestIdRef.current) return;
      setTasks(res.data || []);
      hasLoadedRef.current = true;
      setRefreshError(null);
    } catch (err) {
      if (requestId !== requestIdRef.current) return;
      const message = getApiErrorMessage(err);
      if (showSpinner || !hasLoadedRef.current) {
        setError(message);
      } else {
        setRefreshError(message);
      }
    } finally {
      if (requestId === requestIdRef.current && showSpinner) setLoading(false);
    }
  };

  useEffect(() => {
    loadTasks(true);
    return () => {
      requestIdRef.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (completionTick === handledTickRef.current) return;
    handledTickRef.current = completionTick;
    loadTasks(false);
  }, [completionTick]);

  if (loading) return <LoadingSpinner label="Calculating workspace priorities..." />;
  if (error) return <ErrorMessage message={error} onRetry={() => loadTasks(true)} />;

  const activeTasks = tasks.filter((task) => isActiveStatus(task.status));
  const counts = activeTasks.reduce(
    (accumulator, task) => {
      const band = getPriorityBand(task);
      accumulator[band.key] = (accumulator[band.key] || 0) + 1;
      return accumulator;
    },
    { critical: 0, high: 0, moderate: 0 }
  );
  const averageScore =
    activeTasks.length > 0
      ? activeTasks.reduce((sum, task) => sum + getTaskPriorityScore(task), 0) / activeTasks.length
      : 0;

  const selectedRank = selectedTask
    ? (() => {
        const backendRank = Number(selectedTask.rank);
        if (Number.isFinite(backendRank) && backendRank > 0) return backendRank;
        const index = tasks.findIndex(
          (task) => getTaskId(task) === getTaskId(selectedTask)
        );
        return index >= 0 ? index + 1 : 1;
      })()
    : 0;

  return (
    <>
      <div className="space-y-5 animate-fade-in-up">
        {/* Header */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between pb-3 border-b border-[#1e293b]">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="h-2 w-2 rounded-full bg-rose-500 animate-pulse shadow-[0_0_8px_rgba(239,68,68,0.8)]" />
              <span className="font-mono text-[10px] tracking-widest uppercase text-rose-400 font-semibold">
                PRIORITY RANKING
              </span>
            </div>
            <h1 className="text-2xl font-bold text-white tracking-tight">Priority Queue</h1>
            <p className="text-xs text-slate-400 mt-1 max-w-lg">
              Ranked backlog balancing urgency, deadlines, blockers, business impact, and team capacity.
            </p>
          </div>

          {/* Stat chips */}
          <div className="flex gap-2.5 shrink-0 flex-wrap">
            <div className="cockpit-card px-3.5 py-2 text-center min-w-[100px] bg-[#0f172a] border border-[#1e293b]">
              <p className="font-mono text-[9px] uppercase tracking-wider text-slate-400 font-medium mb-0.5">
                ACTIVE QUEUE
              </p>
              <p className="text-xl font-bold text-white font-mono tabular-nums">
                {activeTasks.length}
              </p>
            </div>
            <div className="cockpit-card px-3.5 py-2 text-center min-w-[100px] bg-rose-950/30 border border-rose-800/40">
              <p className="font-mono text-[9px] uppercase tracking-wider text-rose-400 font-medium mb-0.5">
                P0 CRITICAL
              </p>
              <p className="text-xl font-bold text-rose-400 font-mono tabular-nums">
                {String(counts.critical).padStart(2, '0')}
              </p>
            </div>
          </div>
        </div>

        {refreshError && (
          <RefreshErrorBanner
            message={refreshError}
            onRetry={() => loadTasks(false)}
            onDismiss={() => setRefreshError(null)}
          />
        )}

        {/* Urgency distribution */}
        {activeTasks.length > 0 && (
          <div className="cockpit-card p-5 bg-[#0f172a] border border-[#1e293b] shadow-xl relative overflow-hidden">
            <div className="flex flex-col lg:flex-row lg:items-center gap-6">
              {/* System health score */}
              <div className="shrink-0">
                <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400 font-medium mb-1">
                  AVERAGE URGENCY SCORE
                </p>
                <div className="flex items-baseline gap-1">
                  <span className="text-3xl font-bold text-white font-mono tabular-nums">
                    {averageScore.toFixed(1)}
                  </span>
                  <span className="font-mono text-xs text-slate-500">/ 10.0</span>
                </div>
                <div className="mt-2 h-1.5 w-32 rounded-full bg-[#080d16] border border-[#1e293b] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-blue-500 shadow-[0_0_8px_rgba(0,210,255,0.5)] transition-all duration-700"
                    style={{ width: `${Math.round(averageScore * 10)}%` }}
                  />
                </div>
              </div>

              <div className="h-px lg:h-12 lg:w-px bg-[#1e293b]" />

              {/* Distribution (active tasks only, mutually exclusive bands) */}
              <div className="flex-1 min-w-0">
                <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400 font-semibold mb-2.5">
                  URGENCY SPECTRUM BREAKDOWN
                </p>
                {PRIORITY_BAND_LIST.map((band) => {
                  const count = counts[band.key] || 0;
                  const pct = activeTasks.length ? Math.round((count / activeTasks.length) * 100) : 0;
                  return (
                    <div key={band.key} className="flex items-center gap-3 mb-1.5 font-mono">
                      <span className="text-xs w-28 shrink-0 text-slate-300">{band.label}</span>
                      <div className="flex-1 h-2 rounded-full bg-[#080d16] border border-[#1e293b] overflow-hidden">
                        <div
                          className="h-full rounded-full transition-all duration-700"
                          style={{ width: `${pct}%`, background: band.dot }}
                        />
                      </div>
                      <span
                        className="text-xs font-bold w-12 text-right tabular-nums"
                        style={{ color: band.color }}
                      >
                        {pct}%
                      </span>
                    </div>
                  );
                })}
              </div>

              <div className="h-px lg:h-12 lg:w-px bg-[#1e293b]" />

              {/* Alerts */}
              <div className="shrink-0 flex flex-col gap-2">
                {counts.high > 0 && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] font-mono font-semibold bg-amber-950/60 text-amber-300 border border-amber-800/40">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                    {counts.high} HIGH ESCALATION{counts.high === 1 ? '' : 'S'}
                  </span>
                )}
                {activeTasks.length > 0 && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] font-mono font-semibold bg-cyan-950/60 text-cyan-300 border border-cyan-800/40">
                    <Sparkles className="h-3.5 w-3.5 text-cyan-400" />
                    QUEUE UPDATED
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        <PriorityList tasks={tasks} onSelectTask={setSelectedTask} usersByKey={usersByKey} />
      </div>

      {/* Evaluation explanation modal */}
      {selectedTask && (
        <EvaluationModal
          task={selectedTask}
          rank={selectedRank}
          usersByKey={usersByKey}
          onClose={() => setSelectedTask(null)}
        />
      )}
    </>
  );
}

function EvaluationModal({ task, rank, usersByKey = {}, onClose }) {
  const band = getPriorityBand(task);
  const score = getTaskPriorityScore(task);
  const hasScore = task.priority_score !== null && task.priority_score !== undefined;
  const platforms = getTaskPlatforms(task).map((platform) => getPlatformMeta(platform));
  const assignee = resolveAssignee(task.assignee, usersByKey);
  const taskShortId = getTaskShortId(task);
  const title = task.title || task.task_title || `Task #${taskShortId}`;

  return (
    <Modal
      onClose={onClose}
      labelledBy="priority-evaluation-title"
      panelClassName="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-lg p-6 shadow-2xl flex flex-col justify-between bg-[#0f172a] border border-[#1e293b]"
    >
      <div>
        {/* Header row */}
        <div className="flex items-start gap-3.5 mb-4 pb-3.5 border-b border-[#1e293b]">
          <div
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded bg-[#090d16] border border-[#1e293b]"
          >
            <AlertTriangle className="h-5 w-5" style={{ color: band.color }} />
          </div>

          <div className="flex-1 min-w-0 mt-0.5">
            <div className="flex flex-wrap items-center gap-2 mb-1">
              <span
                className="px-2 py-0.2 rounded text-[9px] font-mono font-semibold uppercase tracking-wider"
                style={{
                  background: band.bg,
                  color: band.color,
                  border: `1px solid ${band.border}`,
                }}
              >
                {band.shortLabel}
              </span>
              <span className="font-mono text-[9px] uppercase tracking-wider text-slate-500">
                TASK_ID: {taskShortId}
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-white rounded p-1 cursor-pointer hover:bg-slate-800 transition-colors shrink-0"
            aria-label="Close evaluation details"
            title="Close evaluation details"
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>

        {/* Title */}
        <h3 id="priority-evaluation-title" className="text-lg font-bold leading-snug mb-3 text-white">
          #{rank > 0 ? rank : 1}. {title}
        </h3>

        {/* Explanation Text */}
        <p className="text-xs text-slate-300 leading-relaxed mb-5 bg-[#090d16] border border-[#1e293b] p-3.5 rounded">
          {task.explanation || task.reason || 'No prioritization evaluation reasoning provided.'}
        </p>
      </div>

      {/* Footer info strip */}
      <div className="flex flex-wrap gap-x-6 gap-y-3 pt-3.5 border-t border-[#1e293b] text-xs">
        <div>
          <p className="font-mono text-[9px] uppercase text-slate-400 mb-1">ASSIGNED LEAD</p>
          <div className="flex items-center gap-1.5">
            <div
              className={`h-5 w-5 rounded-full flex items-center justify-center border text-[9px] font-bold font-mono ${
                assignee.unassigned
                  ? 'bg-slate-800 border-slate-700 text-slate-500'
                  : 'bg-cyan-950/80 border-cyan-800/40 text-cyan-400'
              }`}
            >
              {assignee.initials}
            </div>
            <span className="font-semibold text-slate-200">{assignee.name}</span>
          </div>
        </div>

        <div>
          <p className="font-mono text-[9px] uppercase text-slate-400 mb-1">PRIORITY SCORE</p>
          <span className="font-mono font-bold text-cyan-400 tabular-nums">
            {hasScore ? `${score.toFixed(1)} / 10` : '— / 10'}
          </span>
        </div>

        {platforms.length > 0 && (
          <div>
            <p className="font-mono text-[9px] uppercase text-slate-400 mb-1">SOURCES</p>
            <div className="flex flex-wrap gap-1">
              {platforms.map((platform) => (
                <span
                  key={platform.key}
                  className="px-1.5 py-0.2 rounded text-[9px] font-mono uppercase"
                  style={{
                    background: platform.bg,
                    color: platform.color,
                    border: `1px solid ${platform.border}`,
                  }}
                >
                  {platform.label}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
