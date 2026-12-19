import { Check, CheckCircle2, Hourglass, Loader2, Workflow, X, XCircle } from 'lucide-react';
import { usePipeline } from '../../context/PipelineContext';
import { PIPELINE_STAGES } from '../../constants/pipelineStages';

export default function PipelineExecutionOverlay() {
  const { liveRun, overlayVisible, dismissOverlay } = usePipeline();

  if (!overlayVisible || !liveRun) return null;

  const status = liveRun.status || 'running';
  const isRunning = status === 'running';
  const isCompleted = status === 'completed';
  const isFailed = status === 'failed';
  const currentAgent = liveRun.current_agent;
  const completedAgents = liveRun.agents_completed || [];

  const activeStage = PIPELINE_STAGES.find((stage) => stage.key === currentAgent) || null;
  const completedCount = isCompleted
    ? PIPELINE_STAGES.length
    : completedAgents.filter((key) => PIPELINE_STAGES.some((stage) => stage.key === key)).length;
  const progressPct = isCompleted
    ? 100
    : Math.max(8, Math.round((completedCount / PIPELINE_STAGES.length) * 100));

  const badgeClass = isCompleted
    ? 'bg-emerald-950/60 text-emerald-400 border-emerald-700/50'
    : isFailed
      ? 'bg-rose-950/60 text-rose-400 border-rose-700/50'
      : 'bg-cyan-950/60 text-cyan-300 border-cyan-700/50';

  const handleBackdropClick = () => {
    if (!isRunning) dismissOverlay();
  };

  return (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-fade-in-up"
      onClick={handleBackdropClick}
      role="dialog"
      aria-modal="true"
      aria-label="Pipeline execution progress"
    >
      <div
        className="cockpit-card w-full max-w-2xl overflow-hidden bg-[#0f172a] border border-[#1e293b] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div
          className="absolute -left-12 -top-12 h-40 w-40 rounded-full blur-3xl opacity-20 pointer-events-none"
          style={{ background: 'radial-gradient(circle, #00d2ff, transparent)' }}
        />

        <div className="relative p-5 md:p-6">
          {/* Header */}
          <div className="flex items-start justify-between gap-4 pb-4 mb-5 border-b border-[#1e293b]">
            <div className="flex items-center gap-3 min-w-0">
              <div
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-md border ${
                  isCompleted
                    ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-400'
                    : isFailed
                      ? 'bg-rose-950/60 border-rose-500/40 text-rose-400'
                      : 'bg-cyan-950/60 border-cyan-500/40 text-cyan-400'
                }`}
              >
                {isRunning ? (
                  <Loader2 className="h-5 w-5 animate-spin" />
                ) : isCompleted ? (
                  <CheckCircle2 className="h-5 w-5" />
                ) : (
                  <XCircle className="h-5 w-5" />
                )}
              </div>
              <div className="min-w-0">
                <h3 className="text-sm font-semibold text-white tracking-wide uppercase font-mono">
                  Pipeline Execution
                </h3>
                <p className="font-mono text-[10px] text-slate-400 tracking-wider uppercase mt-0.5 truncate">
                  {liveRun.run_id
                    ? `RUN ID: ${String(liveRun.run_id).slice(0, 8)}`
                    : 'Initializing orchestration...'}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] font-mono tracking-wider uppercase font-semibold border ${badgeClass}`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    isCompleted
                      ? 'bg-emerald-400'
                      : isFailed
                        ? 'bg-rose-400'
                        : 'bg-cyan-400 animate-ping'
                  }`}
                />
                {isCompleted ? 'Completed' : isFailed ? 'Failed' : 'Running'}
              </span>
              {!isRunning && (
                <button
                  type="button"
                  onClick={dismissOverlay}
                  className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-slate-800/60 transition-colors"
                  aria-label="Close pipeline progress"
                >
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>

          {/* Status banner */}
          <div
            className={`mb-5 rounded-md p-3.5 flex items-center justify-between gap-3 border ${
              isCompleted
                ? 'bg-emerald-950/30 border-emerald-500/30'
                : isFailed
                  ? 'bg-rose-950/30 border-rose-500/30'
                  : 'bg-cyan-950/40 border-cyan-500/30'
            }`}
          >
            <div className="flex items-center gap-3 min-w-0">
              {isRunning ? (
                <Workflow className="h-4 w-4 text-cyan-400 shrink-0" />
              ) : isCompleted ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
              ) : (
                <XCircle className="h-4 w-4 text-rose-400 shrink-0" />
              )}
              <div className="min-w-0">
                <p
                  className={`font-mono text-[10px] uppercase tracking-wider font-semibold ${
                    isCompleted ? 'text-emerald-400' : isFailed ? 'text-rose-400' : 'text-cyan-400'
                  }`}
                >
                  {isRunning
                    ? 'Current Stage'
                    : isCompleted
                      ? 'Sync Complete'
                      : 'Execution Failed'}
                </p>
                <p className="text-xs font-medium text-slate-100 mt-0.5 break-words">
                  {isRunning
                    ? activeStage
                      ? `${activeStage.name} — ${activeStage.desc}`
                      : 'Starting pipeline...'
                    : isCompleted
                      ? 'Tasks, quality checks, priorities, and daily plan are up to date.'
                      : liveRun.error || 'Pipeline execution failed. Please try again.'}
                </p>
              </div>
            </div>
            <span className="font-mono text-xs font-semibold text-slate-200 tabular-nums shrink-0">
              {progressPct}%
            </span>
          </div>

          {/* Progress bar */}
          <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-[#1e293b] mb-6">
            <div
              className={`h-full rounded-full transition-all duration-300 ease-out ${
                isCompleted
                  ? 'bg-emerald-400'
                  : isFailed
                    ? 'bg-rose-400'
                    : 'bg-gradient-to-r from-cyan-500 to-blue-400'
              }`}
              style={{ width: `${progressPct}%` }}
            />
            {isRunning && (
              <div className="absolute inset-y-0 left-0 w-1/4 bg-gradient-to-r from-transparent via-cyan-200/80 to-transparent animate-pipeline-scan" />
            )}
          </div>

          {/* Stage grid */}
          <div className="grid grid-cols-3 sm:grid-cols-6 gap-3">
            {PIPELINE_STAGES.map((stage) => {
              const isDone = isCompleted || completedAgents.includes(stage.key);
              const isActive = isRunning && currentAgent === stage.key && !isDone;
              const isStageFailed = isFailed && currentAgent === stage.key && !isDone;

              let nodeClass = 'bg-[#0d121d] border-[#1e293b] text-slate-500';
              let icon = <Hourglass className="h-3.5 w-3.5 opacity-60" />;
              let labelClass = 'text-slate-400';
              let subText = 'Pending';
              let subClass = 'text-slate-500';

              if (isDone) {
                nodeClass = 'bg-emerald-950/50 border-emerald-500/60 text-emerald-400 shadow-[0_0_12px_rgba(16,185,129,0.3)]';
                icon = <Check className="h-3.5 w-3.5 stroke-[2.5]" />;
                labelClass = 'text-slate-100';
                subText = 'Completed';
                subClass = 'text-emerald-400';
              }
              if (isActive) {
                nodeClass = 'bg-cyan-950/70 border-cyan-400 text-cyan-300 shadow-[0_0_14px_rgba(0,210,255,0.4)] animate-pulse';
                icon = <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-300" />;
                labelClass = 'text-cyan-400';
                subText = 'Running...';
                subClass = 'text-cyan-400';
              }
              if (isStageFailed) {
                nodeClass = 'bg-rose-950/50 border-rose-500 text-rose-400 shadow-[0_0_12px_rgba(239,68,68,0.3)]';
                icon = <XCircle className="h-3.5 w-3.5" />;
                labelClass = 'text-rose-400';
                subText = 'Failed';
                subClass = 'text-rose-400';
              }

              return (
                <div key={stage.key} className="flex flex-col items-center gap-2 text-center">
                  <div
                    className={`flex h-9 w-9 items-center justify-center rounded-md border transition-all duration-200 ${nodeClass}`}
                  >
                    {icon}
                  </div>
                  <div className="px-0.5">
                    <p className={`font-mono text-[9px] tracking-wider uppercase font-semibold ${labelClass}`}>
                      {stage.name}
                    </p>
                    <p className={`font-mono text-[8px] mt-0.5 leading-tight ${subClass}`}>
                      {subText}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Footer */}
          <div className="mt-6 pt-4 border-t border-[#1e293b] flex items-center justify-between gap-3">
            <p className="font-mono text-[10px] text-slate-400">
              {isRunning
                ? 'Pipeline running in background. Workspace views refresh automatically.'
                : isCompleted
                  ? 'Refreshing workspace data now...'
                  : 'No workspace changes were applied for a failed run.'}
            </p>
            {!isRunning && (
              <button
                type="button"
                onClick={dismissOverlay}
                className="btn-secondary text-xs shrink-0"
              >
                Close
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
