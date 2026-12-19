import { Layers, GitMerge, EyeOff, Clock, Calendar } from 'lucide-react';
import { getStatusMeta } from '../../constants/tasks';
import { getPriorityBand, getTaskPriorityScore } from '../../constants/priority';
import { getPlatformMeta } from '../../constants/platforms';
import {
  getTaskPlatforms,
  getTaskId,
  resolveAssignee,
} from '../../utils/tasks';
import { formatDeadline } from '../../utils/date';
import { formatEnumLabel } from '../../utils/format';

export default function TaskCard({ task, onClick, selected, usersByKey = {} }) {
  const statusMeta = getStatusMeta(task.status || 'open');
  const platforms = getTaskPlatforms(task).map((platform) => getPlatformMeta(platform));
  const assignee = resolveAssignee(task.assignee, usersByKey);
  const priorityBand = getPriorityBand(task);
  const priorityScore = getTaskPriorityScore(task);
  const deadlineLabel = formatDeadline(task.deadline);
  const hasPriority = task.priority_score !== null && task.priority_score !== undefined;
  const taskId = getTaskId(task);

  return (
    <button
      type="button"
      onClick={onClick}
      className={`cockpit-card w-full p-4 text-left group relative overflow-hidden transition-all duration-150 cursor-pointer active:scale-[0.99] bg-[#0f172a] border ${
        selected
          ? 'border-cyan-400 bg-cyan-950/20 shadow-[0_0_16px_rgba(0,210,255,0.15)] ring-1 ring-cyan-400/40'
          : 'border-[#1e293b] hover:border-slate-600 hover:bg-[#162032]'
      }`}
    >
      {/* Header row: Title & Status badge */}
      <div className="flex items-start justify-between gap-3 mb-2">
        <h4 className="text-xs font-semibold leading-snug line-clamp-2 flex-1 text-slate-100 group-hover:text-cyan-300 transition-colors">
          {task.title || `Task #${taskId || 'unknown'}`}
        </h4>
        <span
          className="shrink-0 text-[9px] font-mono font-semibold tracking-wider px-2 py-0.2 rounded"
          style={{
            background: statusMeta.bg,
            color: statusMeta.color,
            border: `1px solid ${statusMeta.border}`,
          }}
        >
          {statusMeta.label.toUpperCase()}
        </span>
      </div>

      {/* Description preview */}
      {task.description && (
        <p className="text-[11px] leading-relaxed line-clamp-2 mb-3 text-slate-400">
          {task.description}
        </p>
      )}

      {/* Tags row: Hidden, Merged, Platforms */}
      <div className="flex flex-wrap items-center gap-1.5 mb-3">
        {task.is_hidden && (
          <span className="inline-flex items-center gap-1 px-1.5 py-0.2 rounded text-[9px] font-mono tracking-wider uppercase font-semibold bg-amber-950/50 text-amber-400 border border-amber-800/40">
            <EyeOff className="h-2.5 w-2.5" />
            HIDDEN
          </span>
        )}
        {(task.source_count || 0) > 1 && (
          <span className="inline-flex items-center gap-1 px-1.5 py-0.2 rounded text-[9px] font-mono tracking-wider uppercase font-semibold bg-cyan-950/50 text-cyan-400 border border-cyan-800/40">
            <GitMerge className="h-2.5 w-2.5" />
            {task.source_count} FUSED
          </span>
        )}
        <span
          className="inline-flex items-center px-1.5 py-0.2 rounded text-[9px] font-mono tracking-wider uppercase font-semibold"
          style={{
            background: priorityBand.bg,
            color: priorityBand.color,
            border: `1px solid ${priorityBand.border}`,
          }}
        >
          {priorityBand.label}
          {hasPriority ? ` · ${priorityScore.toFixed(1)}` : ''}
        </span>
        {platforms.slice(0, 3).map((platform) => (
          <span
            key={platform.key}
            className="inline-flex items-center px-1.5 py-0.2 rounded text-[9px] font-mono tracking-wider uppercase font-medium"
            style={{
              background: platform.bg,
              color: platform.color,
              border: `1px solid ${platform.border}`,
            }}
          >
            {platform.label}
          </span>
        ))}
        {platforms.length > 3 && (
          <span className="font-mono text-[9px] text-slate-500">+{platforms.length - 3}</span>
        )}
      </div>

      {/* Metadata row */}
      {(deadlineLabel || task.estimated_hours) && (
        <div className="mb-2 flex flex-wrap items-center gap-3 font-mono text-[9px] text-slate-400">
          {task.estimated_hours !== null && task.estimated_hours !== undefined && (
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3 w-3 text-slate-500" />
              {Number(task.estimated_hours).toFixed(1).replace(/\.0$/, '')}h
            </span>
          )}
          {deadlineLabel && (
            <span className="inline-flex items-center gap-1">
              <Calendar className="h-3 w-3 text-slate-500" />
              {deadlineLabel}
            </span>
          )}
        </div>
      )}

      {/* Footer: Type, Assignee */}
      <div className="flex items-center justify-between gap-2 pt-2.5 border-t border-[#1e293b]/70">
        <span className="flex min-w-0 items-center gap-1 text-slate-400">
          <Layers className="h-3 w-3 shrink-0 text-slate-500" />
          <span className="truncate font-mono text-[9px] tracking-wider uppercase">
            {formatEnumLabel(task.type || task.task_type || 'task')}
          </span>
        </span>

        <div className="flex shrink-0 items-center gap-1.5">
          <div
            className={`h-4.5 w-4.5 rounded-full flex items-center justify-center font-mono text-[8px] font-bold uppercase ${
              assignee.unassigned
                ? 'text-slate-500 bg-slate-800 border border-slate-700'
                : 'text-slate-900 bg-cyan-400'
            }`}
          >
            {assignee.initials}
          </div>
          <span
            className={`text-[11px] truncate max-w-[110px] ${
              assignee.unassigned ? 'text-slate-500' : 'text-slate-300 font-medium'
            }`}
            title={assignee.name}
          >
            {assignee.name}
          </span>
        </div>
      </div>
    </button>
  );
}
