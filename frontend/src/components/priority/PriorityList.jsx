import { useMemo } from 'react';
import PriorityCard from './PriorityCard';
import EmptyState from '../common/EmptyState';
import { getPriorityBand, getTaskPriorityScore } from '../../constants/priority';
import { getStatusMeta } from '../../constants/tasks';
import {
  getTaskId,
  getTaskPlatforms,
  resolveAssignee,
} from '../../utils/tasks';
import { formatEnumLabel } from '../../utils/format';

function getItemRank(task, index) {
  const numeric = Number(task?.rank);
  return Number.isFinite(numeric) && numeric > 0 ? numeric : index + 1;
}

export default function PriorityList({ tasks = [], onSelectTask, usersByKey = {} }) {
  const rankedTasks = useMemo(() => {
    const allHaveBackendRank = tasks.every((task) => {
      const numeric = Number(task?.rank);
      return Number.isFinite(numeric) && numeric > 0;
    });
    const items = tasks.map((task, index) => ({
      task,
      rank: getItemRank(task, index),
      key: getTaskId(task) || task.id || `rank-${index}`,
    }));
    if (allHaveBackendRank) {
      items.sort((a, b) => a.rank - b.rank);
    }
    return items;
  }, [tasks]);

  if (rankedTasks.length === 0) {
    return <EmptyState message="No ranked tasks available. Run the pipeline first." />;
  }

  // Rank 1 featured, then 3-column grid for ranks 2-4, then table for the rest
  const [topItem, ...restItems] = rankedTasks;
  const gridItems = restItems.slice(0, 3);
  const tableItems = restItems.slice(3);

  return (
    <div className="space-y-4">
      {/* Featured #1 */}
      <div className="animate-fade-in-up stagger-1">
        <PriorityCard
          task={topItem.task}
          rank={topItem.rank}
          usersByKey={usersByKey}
          onClick={() => onSelectTask(topItem.task)}
        />
      </div>

      {/* Grid #2–4 */}
      {gridItems.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 animate-fade-in-up stagger-2">
          {gridItems.map(({ task, rank, key }) => (
            <PriorityCard
              key={key}
              task={task}
              rank={rank}
              usersByKey={usersByKey}
              onClick={() => onSelectTask(task)}
            />
          ))}
        </div>
      )}

      {/* Table for remaining */}
      {tableItems.length > 0 && (
        <div className="glass-card overflow-hidden animate-fade-in-up stagger-3">
          <div
            className="flex items-center justify-between px-5 py-3 relative"
            style={{ borderBottom: '0.5px solid rgba(255,255,255,0.06)' }}
          >
            <h3 className="font-headline text-sm font-semibold" style={{ color: 'var(--on-surface)' }}>
              Remaining Backlog Priority Rankings
            </h3>
          </div>

          {/* Column headers */}
          <div
            className="hidden sm:grid grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_minmax(0,1fr)_2.25rem] gap-4 px-5 py-2.5"
            style={{ borderBottom: '0.5px solid rgba(255,255,255,0.04)' }}
          >
            {['Task Details', 'Priority Score', 'Status', 'Evaluate'].map((heading) => (
              <span
                key={heading}
                className={`label-caps ${heading === 'Evaluate' ? 'sr-only' : ''}`}
                style={{ color: 'var(--outline)', fontSize: '0.55rem' }}
              >
                {heading}
              </span>
            ))}
          </div>

          {/* Rows */}
          {tableItems.map(({ task, rank, key }) => {
            const score = getTaskPriorityScore(task);
            const hasScore = task.priority_score !== null && task.priority_score !== undefined;
            const bars = Math.max(0, Math.min(5, Math.round((score / 10) * 5)));
            const band = getPriorityBand(task);
            const statusMeta = getStatusMeta(task.status);
            const platforms = getTaskPlatforms(task);
            const typeLabel = formatEnumLabel(
              task.task_type || task.type || platforms[0] || task.source || 'task'
            );
            const assignee = resolveAssignee(task.assignee, usersByKey);
            const title = task.title || task.task_title || `Task #${rank}`;

            return (
              <div
                key={key}
                className="hairline-row grid grid-cols-1 sm:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_minmax(0,1fr)_2.25rem] gap-3 sm:gap-4 items-center px-5 py-3.5 hover:bg-white/2 transition-colors"
              >
                {/* Task details (keyboard accessible trigger) */}
                <button
                  type="button"
                  onClick={() => onSelectTask(task)}
                  className="min-w-0 text-left cursor-pointer rounded focus:outline-none focus-visible:ring-1 focus-visible:ring-cyan-400"
                  aria-label={`View evaluation for rank ${rank}, ${title}`}
                >
                  <p className="font-body text-xs font-semibold truncate" style={{ color: 'var(--on-surface)' }}>
                    #{rank}. {title}
                  </p>
                  <p className="font-body mt-0.5 uppercase truncate" style={{ color: 'var(--outline)', fontSize: '0.6rem' }}>
                    {typeLabel} · {assignee.name}
                  </p>
                </button>

                {/* Priority score bars + value */}
                <div className="flex items-center gap-2">
                  <div className="flex items-center gap-0.5" aria-hidden="true">
                    {Array.from({ length: 5 }).map((_, b) => (
                      <div
                        key={b}
                        className="h-1.5 w-3 sm:w-4 rounded-sm transition-all"
                        style={{
                          background:
                            b < bars
                              ? band.dot
                              : 'rgba(255,255,255,0.06)',
                        }}
                      />
                    ))}
                  </div>
                  <span className="font-headline text-xs font-semibold tabular-nums" style={{ color: 'var(--primary)' }}>
                    {hasScore ? `${score.toFixed(1)} / 10` : '— / 10'}
                  </span>
                </div>

                {/* Status */}
                <div className="flex items-center gap-1.5">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: statusMeta.color }} />
                  <span className="font-body text-xs" style={{ color: 'var(--on-surface-variant)' }}>
                    {statusMeta.label}
                  </span>
                </div>

                {/* Action */}
                <button
                  type="button"
                  onClick={() => onSelectTask(task)}
                  className="flex h-7 w-7 items-center justify-center rounded-lg transition-colors hover:bg-white/5 cursor-pointer focus:outline-none focus-visible:ring-1 focus-visible:ring-cyan-400 justify-self-start sm:justify-self-auto"
                  style={{ border: '0.5px solid rgba(255,255,255,0.08)' }}
                  aria-label={`View evaluation for ${title}`}
                  title="View evaluation"
                >
                  <svg
                    className="h-3.5 w-3.5"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                    style={{ color: 'var(--outline)' }}
                    aria-hidden="true"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"
                    />
                  </svg>
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
