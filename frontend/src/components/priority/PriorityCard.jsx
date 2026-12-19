import { AlertTriangle, ShieldAlert, Zap } from 'lucide-react';
import { getPriorityBand, getTaskPriorityScore } from '../../constants/priority';
import { getPlatformMeta } from '../../constants/platforms';
import { getTaskPlatforms, getTaskShortId, resolveAssignee } from '../../utils/tasks';

export default function PriorityCard({ task, rank, onClick, usersByKey = {} }) {
  const explanation = task.explanation || task.reason || 'No prioritization reasoning provided.';
  const platforms = getTaskPlatforms(task).map((platform) => getPlatformMeta(platform));
  const priorityBand = getPriorityBand(task);
  const score = getTaskPriorityScore(task);
  const hasScore = task.priority_score !== null && task.priority_score !== undefined;
  const assignee = resolveAssignee(task.assignee, usersByKey);
  const taskShortId = getTaskShortId(task);
  const title = task.title || task.task_title || `Task #${taskShortId}`;

  // Featured card for rank #1
  if (rank === 1) {
    return (
      <button
        type="button"
        onClick={onClick}
        className="cockpit-card priority-featured-card p-5 md:p-6 relative overflow-hidden text-left w-full cursor-pointer transition-all duration-200 block shadow-2xl bg-gradient-to-br from-[#1c131d] via-[#111827] to-[#0a0e17] border border-rose-500/40 hover:border-rose-500 hover:-translate-y-0.5"
      >
        {/* Large stylized watermark */}
        <div className="absolute top-2 right-6 font-mono text-7xl font-black select-none pointer-events-none text-rose-500/10">
          #01
        </div>

        <div className="flex flex-col lg:flex-row lg:items-start gap-5 relative z-10">
          {/* Beacon icon */}
          <div
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border shadow-[0_0_16px_rgba(239,68,68,0.35)]"
            style={{ background: priorityBand.bg, borderColor: priorityBand.border }}
          >
            <AlertTriangle className="h-6 w-6 animate-pulse" style={{ color: priorityBand.color }} />
          </div>

          <div className="flex-1 min-w-0">
            {/* Header chip row */}
            <div className="flex flex-wrap items-center gap-2 mb-2">
              <span
                className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase font-bold"
                style={{
                  background: priorityBand.bg,
                  color: priorityBand.color,
                  border: `1px solid ${priorityBand.border}`,
                }}
              >
                <span
                  className="h-1.5 w-1.5 rounded-full animate-ping"
                  style={{ background: priorityBand.dot }}
                />
                {priorityBand.shortLabel}
              </span>
              <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                TASK_ID: {taskShortId}
              </span>
            </div>

            <h3 className="text-lg md:text-xl font-bold leading-snug mb-2 text-white tracking-tight">
              #{rank}. {title}
            </h3>

            <p className="text-xs md:text-sm leading-relaxed mb-4 max-w-3xl text-slate-300 bg-[#090d16] p-3.5 rounded border border-[#1e293b]">
              {explanation}
            </p>

            {/* Meta row */}
            <div className="flex flex-wrap items-center gap-6 pt-2 border-t border-[#1e293b]">
              <div>
                <p className="font-mono text-[9px] uppercase tracking-wider text-slate-400 font-medium mb-1">
                  ASSIGNED LEAD
                </p>
                <div className="flex items-center gap-2">
                  <div
                    className={`h-5 w-5 rounded-full flex items-center justify-center font-mono text-[8px] font-bold uppercase ${
                      assignee.unassigned
                        ? 'text-slate-500 bg-slate-800 border border-slate-700'
                        : 'text-slate-900 bg-cyan-400'
                    }`}
                  >
                    {assignee.initials}
                  </div>
                  <span className="text-xs font-semibold text-slate-200">{assignee.name}</span>
                </div>
              </div>

              <div>
                <p className="font-mono text-[9px] uppercase tracking-wider text-slate-400 font-medium mb-1">
                  PRIORITY SCORE
                </p>
                <div className="flex items-baseline gap-1">
                  <span className="text-base font-bold text-cyan-400 font-mono tabular-nums">
                    {hasScore ? score.toFixed(1) : '—'}
                  </span>
                  <span className="font-mono text-[10px] text-slate-500">/ 10.0</span>
                </div>
              </div>

              {platforms.length > 0 && (
                <div>
                  <p className="font-mono text-[9px] uppercase tracking-wider text-slate-400 font-medium mb-1">
                    FUSED PLATFORMS
                  </p>
                  <div className="flex flex-wrap gap-1">
                    {platforms.slice(0, 4).map((platform) => (
                      <span
                        key={platform.key}
                        className="px-1.5 py-0.2 rounded text-[9px] font-mono tracking-wider uppercase font-medium"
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
          </div>
        </div>
      </button>
    );
  }

  // Regular cards (rank 2+)
  return (
    <button
      type="button"
      onClick={onClick}
      className="cockpit-card p-4 relative overflow-hidden text-left w-full cursor-pointer block transition-all duration-150 bg-[#0f172a] border border-[#1e293b] hover:border-slate-600 hover:bg-[#162032]"
    >
      {/* Rank watermark */}
      <div className="absolute top-2 right-3 font-mono text-3xl font-black select-none pointer-events-none text-slate-700/30">
        {rank < 10 ? `0${rank}` : rank}
      </div>

      {/* Badge & Title */}
      <div className="flex items-start gap-2.5 mb-2">
        <div
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded"
          style={{ background: priorityBand.bg, border: `1px solid ${priorityBand.border}` }}
        >
          {priorityBand.key === 'moderate' ? (
            <ShieldAlert className="h-3.5 w-3.5" style={{ color: priorityBand.color }} />
          ) : (
            <Zap className="h-3.5 w-3.5" style={{ color: priorityBand.color }} />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <span
            className="inline-block text-[9px] font-mono font-semibold tracking-wider uppercase px-1.5 py-0.2 rounded mb-1"
            style={{
              background: priorityBand.bg,
              color: priorityBand.color,
              border: `1px solid ${priorityBand.border}`,
            }}
          >
            {priorityBand.shortLabel}
          </span>
          <h4 className="text-xs font-semibold leading-snug text-white">
            #{rank}. {title}
          </h4>
        </div>
      </div>

      <p className="text-[11px] leading-relaxed line-clamp-2 mb-3 text-slate-400">{explanation}</p>

      {/* Footer */}
      <div className="flex items-center justify-between pt-2.5 border-t border-[#1e293b]/70">
        <div className="flex items-center gap-1.5 min-w-0">
          <div
            className={`h-4.5 w-4.5 shrink-0 rounded-full flex items-center justify-center text-[8px] font-mono font-bold uppercase ${
              assignee.unassigned
                ? 'text-slate-500 bg-slate-800 border border-slate-700'
                : 'text-slate-900 bg-cyan-400'
            }`}
          >
            {assignee.initials}
          </div>
          <span className="text-[10px] text-slate-400 font-mono truncate" title={assignee.name}>
            {assignee.name}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <span className="font-mono text-xs font-bold text-cyan-400 tabular-nums">
            {hasScore ? score.toFixed(1) : '—'}
          </span>
          <span className="font-mono text-[9px] text-slate-500">/ 10</span>
        </div>
      </div>
    </button>
  );
}
