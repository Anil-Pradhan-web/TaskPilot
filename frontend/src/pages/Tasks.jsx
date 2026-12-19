import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Filter,
  RotateCcw,
  Search,
  X,
} from 'lucide-react';
import { getTasks, getApiErrorMessage } from '../services/api';
import { usePipeline } from '../context/PipelineContext';
import TaskList from '../components/tasks/TaskList';
import TaskDetail from '../components/tasks/TaskDetail';
import LoadingSpinner from '../components/common/LoadingSpinner';
import ErrorMessage from '../components/common/ErrorMessage';
import RefreshErrorBanner from '../components/common/RefreshErrorBanner';
import useUserDirectory from '../hooks/useUserDirectory';
import {
  TASK_STATUS_OPTIONS,
  getStatusMeta,
  normalizeTaskStatus,
} from '../constants/tasks';
import { getTaskPriorityScore } from '../constants/priority';
import { getPlatformMeta } from '../constants/platforms';
import { DEFAULT_TASKS_PAGE_SIZE } from '../constants/app';
import {
  UNASSIGNED_FILTER_VALUE,
  UNASSIGNED_LABEL,
  getAssigneeFilterValue,
  getTaskId,
  getTaskPlatforms,
  resolveAssignee,
} from '../utils/tasks';
import { formatEnumLabel } from '../utils/format';

const SORT_OPTIONS = [
  { value: 'priority', label: 'Sort: Priority' },
  { value: 'deadline', label: 'Sort: Deadline' },
  { value: 'urgency', label: 'Sort: Urgency' },
  { value: 'newest', label: 'Sort: Newest' },
];

const URGENCY_ORDER = { critical: 4, high: 3, medium: 2, low: 1 };
const urgencyRank = (task) => URGENCY_ORDER[String(task?.urgency || '').toLowerCase()] || 0;
const deadlineTimestamp = (value) => {
  if (!value) return Number.POSITIVE_INFINITY;
  const timestamp = Date.parse(value);
  return Number.isNaN(timestamp) ? Number.POSITIVE_INFINITY : timestamp;
};
const createdAtTimestamp = (value) => {
  if (!value) return 0;
  const timestamp = Date.parse(value);
  return Number.isNaN(timestamp) ? 0 : timestamp;
};

export default function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const searchQuery = searchParams.get('q') || '';
  const { completionTick } = usePipeline();
  const handledTickRef = useRef(completionTick);
  const { usersByKey } = useUserDirectory();

  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshError, setRefreshError] = useState(null);
  const [selectedTask, setSelectedTask] = useState(null);
  const [statusFilter, setStatusFilter] = useState('all');
  const [typeFilter, setTypeFilter] = useState('all');
  const [assigneeFilter, setAssigneeFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [sortBy, setSortBy] = useState('priority');
  const [searchInput, setSearchInput] = useState(searchQuery);
  const [page, setPage] = useState(1);

  const requestIdRef = useRef(0);
  const hasLoadedRef = useRef(false);

  const loadTasks = async (showSpinner = true) => {
    const requestId = ++requestIdRef.current;
    if (showSpinner) setLoading(true);
    setError(null);
    try {
      const res = await getTasks();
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

  useEffect(() => {
    setSearchInput(searchQuery);
    setPage(1);
  }, [searchQuery]);

  const statusOptions = useMemo(() => {
    const present = new Set(tasks.map((task) => normalizeTaskStatus(task.status)).filter(Boolean));
    const known = TASK_STATUS_OPTIONS.filter((option) => present.has(option.value)).map((option) => ({
      value: option.value,
      label: `Status: ${option.label}`,
    }));
    const unknown = [...present]
      .filter((value) => !TASK_STATUS_OPTIONS.some((option) => option.value === value))
      .map((value) => ({ value, label: `Status: ${getStatusMeta(value).label}` }));
    return [{ value: 'all', label: 'Status: All' }, ...known, ...unknown];
  }, [tasks]);

  const typeOptions = useMemo(() => {
    const map = new Map();
    tasks.forEach((task) => {
      const raw = task.type || task.task_type || task.source || '';
      const value = String(raw).trim().toLowerCase();
      if (value && !map.has(value)) map.set(value, formatEnumLabel(raw));
    });
    return [
      { value: 'all', label: 'Type: All' },
      ...[...map.entries()]
        .sort((a, b) => a[1].localeCompare(b[1]))
        .map(([value, label]) => ({ value, label: `Type: ${label}` })),
    ];
  }, [tasks]);

  const assigneeOptions = useMemo(() => {
    const map = new Map();
    tasks.forEach((task) => {
      const value = getAssigneeFilterValue(task.assignee);
      if (map.has(value)) return;
      if (value === UNASSIGNED_FILTER_VALUE) {
        map.set(value, UNASSIGNED_LABEL);
      } else {
        map.set(value, resolveAssignee(task.assignee, usersByKey).name);
      }
    });
    return [
      { value: 'all', label: 'Assignee: All' },
      ...[...map.entries()]
        .sort((a, b) => a[1].localeCompare(b[1]))
        .map(([value, label]) => ({ value, label: `Assignee: ${label}` })),
    ];
  }, [tasks, usersByKey]);

  const sourceOptions = useMemo(() => {
    const set = new Set();
    tasks.forEach((task) => {
      getTaskPlatforms(task).forEach((platform) => set.add(platform));
    });
    return [
      { value: 'all', label: 'Platform: All' },
      ...[...set]
        .sort((a, b) => getPlatformMeta(a).label.localeCompare(getPlatformMeta(b).label))
        .map((value) => ({ value, label: `Platform: ${getPlatformMeta(value).label}` })),
    ];
  }, [tasks]);

  // Drop stale selected filters after a refresh removes matching values.
  useEffect(() => {
    if (statusFilter !== 'all' && !statusOptions.some((option) => option.value === statusFilter)) {
      setStatusFilter('all');
    }
  }, [statusFilter, statusOptions]);

  useEffect(() => {
    if (typeFilter !== 'all' && !typeOptions.some((option) => option.value === typeFilter)) {
      setTypeFilter('all');
    }
  }, [typeFilter, typeOptions]);

  useEffect(() => {
    if (assigneeFilter !== 'all' && !assigneeOptions.some((option) => option.value === assigneeFilter)) {
      setAssigneeFilter('all');
    }
  }, [assigneeFilter, assigneeOptions]);

  useEffect(() => {
    if (sourceFilter !== 'all' && !sourceOptions.some((option) => option.value === sourceFilter)) {
      setSourceFilter('all');
    }
  }, [sourceFilter, sourceOptions]);

  useEffect(() => {
    setPage(1);
  }, [searchInput, statusFilter, typeFilter, assigneeFilter, sourceFilter, sortBy]);

  const filteredTasks = useMemo(() => {
    const query = searchInput.trim().toLowerCase();
    const matched = tasks.filter((task) => {
      if (statusFilter !== 'all' && normalizeTaskStatus(task.status) !== statusFilter) return false;
      if (typeFilter !== 'all') {
        const typeValue = String(task.type || task.task_type || task.source || '')
          .trim()
          .toLowerCase();
        if (typeValue !== typeFilter) return false;
      }
      if (assigneeFilter !== 'all') {
        if (getAssigneeFilterValue(task.assignee) !== assigneeFilter) return false;
      }
      if (sourceFilter !== 'all' && !getTaskPlatforms(task).includes(sourceFilter)) return false;

      if (query) {
        const assignee = resolveAssignee(task.assignee, usersByKey);
        const platforms = getTaskPlatforms(task);
        const haystack = [
          task.title,
          task.description,
          getTaskId(task),
          task.task_type,
          task.type,
          task.assignee,
          assignee.name,
          task.source,
          ...platforms,
          ...platforms.map((platform) => getPlatformMeta(platform).label),
          task.agent_summary,
          getStatusMeta(task.status).label,
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        if (!haystack.includes(query)) return false;
      }
      return true;
    });

    return matched.sort((a, b) => {
      if (sortBy === 'priority') {
        const aHasScore = a.priority_score !== null && a.priority_score !== undefined;
        const bHasScore = b.priority_score !== null && b.priority_score !== undefined;
        if (aHasScore && bHasScore) {
          const diff = Number(b.priority_score) - Number(a.priority_score);
          if (diff !== 0) return diff;
        } else if (aHasScore !== bHasScore) {
          return aHasScore ? -1 : 1;
        }
        const urgencyDiff = urgencyRank(b) - urgencyRank(a);
        if (urgencyDiff !== 0) return urgencyDiff;
        const rankA = a.priority_rank ?? Number.POSITIVE_INFINITY;
        const rankB = b.priority_rank ?? Number.POSITIVE_INFINITY;
        return rankA - rankB;
      }
      if (sortBy === 'deadline') {
        const diff = deadlineTimestamp(a.deadline) - deadlineTimestamp(b.deadline);
        if (diff !== 0 && Number.isFinite(diff)) return diff;
        return getTaskPriorityScore(b) - getTaskPriorityScore(a);
      }
      if (sortBy === 'urgency') {
        const diff = urgencyRank(b) - urgencyRank(a);
        if (diff !== 0) return diff;
        return getTaskPriorityScore(b) - getTaskPriorityScore(a);
      }
      if (sortBy === 'newest') {
        const diff = createdAtTimestamp(b.created_at) - createdAtTimestamp(a.created_at);
        if (diff !== 0) return diff;
      }
      return 0;
    });
  }, [
    tasks,
    searchInput,
    statusFilter,
    typeFilter,
    assigneeFilter,
    sourceFilter,
    usersByKey,
    sortBy,
  ]);

  const totalPages = Math.max(1, Math.ceil(filteredTasks.length / DEFAULT_TASKS_PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pagedTasks = filteredTasks.slice(
    (safePage - 1) * DEFAULT_TASKS_PAGE_SIZE,
    safePage * DEFAULT_TASKS_PAGE_SIZE
  );

  useEffect(() => {
    if (page > totalPages) setPage(totalPages);
  }, [page, totalPages]);

  const updateSearch = (value) => {
    setSearchInput(value);
    setPage(1);
    const next = new URLSearchParams(searchParams);
    if (value.trim()) next.set('q', value);
    else next.delete('q');
    setSearchParams(next, { replace: true });
  };

  const resetFilters = () => {
    updateSearch('');
    setStatusFilter('all');
    setTypeFilter('all');
    setAssigneeFilter('all');
    setSourceFilter('all');
    setSortBy('priority');
    setPage(1);
  };

  const hasActiveFilters =
    Boolean(searchInput.trim()) ||
    statusFilter !== 'all' ||
    typeFilter !== 'all' ||
    assigneeFilter !== 'all' ||
    sourceFilter !== 'all' ||
    sortBy !== 'priority';

  const handleSelectTask = (task) => {
    setSelectedTask(task);
    document.querySelector('main')?.scrollTo({ top: 0, behavior: 'smooth' });
  };

  if (loading) return <LoadingSpinner label="Loading workspace tasks..." />;
  if (error) return <ErrorMessage message={error} onRetry={() => loadTasks(true)} />;

  const selectConfigs = [
    {
      key: 'status',
      value: statusFilter,
      set: setStatusFilter,
      options: statusOptions,
      ariaLabel: 'Filter tasks by status',
    },
    {
      key: 'type',
      value: typeFilter,
      set: setTypeFilter,
      options: typeOptions,
      ariaLabel: 'Filter tasks by type',
    },
    {
      key: 'assignee',
      value: assigneeFilter,
      set: setAssigneeFilter,
      options: assigneeOptions,
      ariaLabel: 'Filter tasks by assignee',
    },
    {
      key: 'source',
      value: sourceFilter,
      set: setSourceFilter,
      options: sourceOptions,
      ariaLabel: 'Filter tasks by platform',
    },
  ];

  const rangeStart = filteredTasks.length === 0 ? 0 : (safePage - 1) * DEFAULT_TASKS_PAGE_SIZE + 1;
  const rangeEnd = Math.min(safePage * DEFAULT_TASKS_PAGE_SIZE, filteredTasks.length);

  return (
    <>
      <div className="space-y-5 animate-fade-in-up">
        {/* Header */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between pb-3 border-b border-[#1e293b]">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="h-2 w-2 rounded-full bg-cyan-400 shadow-[0_0_8px_rgba(0,210,255,0.8)]" />
              <span className="font-mono text-[10px] tracking-widest uppercase text-cyan-400 font-semibold">
                TASK DIRECTORY
              </span>
            </div>
            <h1 className="text-2xl font-bold text-white tracking-tight">Task Directory</h1>
            <p className="text-xs text-slate-400 mt-1 max-w-lg leading-relaxed">
              Search, filter, sort, and manage tasks gathered from every connected workspace source.
            </p>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto">
            <div className="px-3 py-1.5 rounded-md bg-[#0f172a] border border-[#1e293b] flex items-center gap-2">
              <span className="text-base font-bold text-cyan-400 font-mono tabular-nums">
                {filteredTasks.length}
              </span>
              <span className="font-mono text-[9px] text-slate-400 uppercase tracking-wider">
                {filteredTasks.length === 1 ? 'TASK MATCH' : 'TASKS MATCHED'}
              </span>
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

        {/* Search + Filter bar */}
        <div className="cockpit-card p-3 space-y-2.5 bg-[#0f172a] border border-[#1e293b]">
          <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center">
            <div className="flex min-w-0 flex-1 items-center gap-2 rounded border border-[#1e293b] bg-[#090d16] px-3 py-1.5 focus-within:border-cyan-400">
              <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" />
              <input
                type="search"
                value={searchInput}
                onChange={(event) => updateSearch(event.target.value)}
                placeholder="Search tasks, assignees, IDs, or platforms..."
                aria-label="Search tasks"
                className="w-full bg-transparent border-0 outline-none text-xs text-slate-200 placeholder:text-slate-500"
              />
              {searchInput && (
                <button
                  type="button"
                  onClick={() => updateSearch('')}
                  aria-label="Clear task search"
                  className="rounded p-0.5 text-slate-400 hover:text-white cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <div className="flex items-center gap-2">
              <div className="relative min-w-[150px] flex-1 sm:flex-none">
                <ArrowUpDown className="pointer-events-none absolute left-2.5 top-1/2 h-3 w-3 -translate-y-1/2 text-slate-500" />
                <select
                  value={sortBy}
                  onChange={(event) => setSortBy(event.target.value)}
                  aria-label="Sort tasks"
                  className="w-full appearance-none bg-[#090d16] hover:bg-[#111827] border border-[#1e293b] focus:border-cyan-400 pl-7 pr-3 py-1.5 text-xs font-mono rounded cursor-pointer text-slate-200 outline-none transition-all"
                >
                  {SORT_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>

              {hasActiveFilters && (
                <button
                  type="button"
                  onClick={resetFilters}
                  className="inline-flex items-center gap-1.5 rounded border border-[#1e293b] bg-[#090d16] px-2.5 py-1.5 text-[10px] font-mono uppercase tracking-wider text-slate-300 hover:border-cyan-500/40 hover:text-cyan-300 cursor-pointer shrink-0"
                >
                  <RotateCcw className="h-3 w-3" />
                  Reset
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 mr-1 pl-1">
              <Filter className="h-3.5 w-3.5 text-cyan-400" />
              <span className="font-mono text-[10px] uppercase tracking-wider text-slate-300 font-semibold">
                FILTERS:
              </span>
            </div>

            {selectConfigs.map(({ key, value, set, options, ariaLabel }) => (
              <div key={key} className="relative">
                <select
                  value={value}
                  onChange={(event) => set(event.target.value)}
                  aria-label={ariaLabel}
                  className="appearance-none bg-[#090d16] hover:bg-[#111827] border border-[#1e293b] focus:border-cyan-400 px-3 py-1.5 pr-7 text-xs font-mono rounded cursor-pointer min-w-[130px] text-slate-200 outline-none transition-all"
                >
                  {options.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <div className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 text-[9px]">
                  ▼
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Task list */}
        <div className="w-full">
          <TaskList
            tasks={pagedTasks}
            onSelectTask={handleSelectTask}
            selectedTaskId={getTaskId(selectedTask)}
            usersByKey={usersByKey}
          />
        </div>

        {filteredTasks.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 font-mono text-[10px] text-slate-400">
            <span>
              Showing {rangeStart}–{rangeEnd} of {filteredTasks.length}
            </span>
            {totalPages > 1 && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                  disabled={safePage <= 1}
                  className="inline-flex items-center gap-1 rounded border border-[#1e293b] bg-[#0f172a] px-2.5 py-1.5 text-[10px] uppercase tracking-wider text-slate-300 hover:border-cyan-500/40 hover:text-cyan-300 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                >
                  <ChevronLeft className="h-3 w-3" />
                  Prev
                </button>
                <span className="tabular-nums">
                  Page {safePage} / {totalPages}
                </span>
                <button
                  type="button"
                  onClick={() => setPage((current) => Math.min(totalPages, current + 1))}
                  disabled={safePage >= totalPages}
                  className="inline-flex items-center gap-1 rounded border border-[#1e293b] bg-[#0f172a] px-2.5 py-1.5 text-[10px] uppercase tracking-wider text-slate-300 hover:border-cyan-500/40 hover:text-cyan-300 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                >
                  Next
                  <ChevronRight className="h-3 w-3" />
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Task Detail Modal Pop-up */}
      {selectedTask && (
        <TaskDetail
          task={selectedTask}
          tasks={tasks}
          onClose={() => setSelectedTask(null)}
          onTaskUpdated={() => loadTasks(false)}
        />
      )}
    </>
  );
}
