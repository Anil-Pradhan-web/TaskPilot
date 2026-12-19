import { useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams, useLocation } from 'react-router-dom';
import {
  Menu, Play, Loader2, CheckCircle2, XCircle,
  Search, Bell, Sun, Moon,
} from 'lucide-react';
import { useTheme } from '../../context/ThemeContext';
import { usePipeline } from '../../context/PipelineContext';
import {
  getLatestPipelineRun,
  getTasks,
  getRankedTasks,
  getWorkloadAnalytics,
} from '../../services/api';
import { buildWorkspaceNotifications } from '../../utils/notifications';
import { resolveTodayOrLatestPlan } from '../../utils/plans';
import { getTodayStr } from '../../utils/date';
import { NOTIFICATION_POLL_MS } from '../../constants/app';

const PAGE_TITLES = {
  '/':         'Command Center',
  '/tasks':    'Task Directory',
  '/quality':  'Task Health',
  '/priority': 'Priority Queue',
  '/planner':  'Daily Planner',
  '/chat':     'Incident Desk',
};

export default function Header({ onMenuClick }) {
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const { isRunning: isPipelineRunning, notice, startPipeline, completionTick } = usePipeline();
  const handledTickRef = useRef(completionTick);
  const requestIdRef = useRef(0);
  const mountedRef = useRef(true);

  const [searchVal, setSearchVal] = useState(searchParams.get('q') || '');
  const [notifications, setNotifications] = useState([]);
  const [showNotifications, setShowNotifications] = useState(false);

  // Sync search input with URL search param
  useEffect(() => {
    setSearchVal(searchParams.get('q') || '');
  }, [searchParams]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    const query = searchVal.trim();
    navigate(query ? `/tasks?q=${encodeURIComponent(query)}` : '/tasks');
  };

  const loadNotifications = async () => {
    const requestId = ++requestIdRef.current;
    const [tasksRes, rankedRes, runRes, workloadRes, planRes] = await Promise.allSettled([
      getTasks(),
      getRankedTasks(),
      getLatestPipelineRun(),
      getWorkloadAnalytics(),
      resolveTodayOrLatestPlan(getTodayStr()),
    ]);

    if (requestId !== requestIdRef.current || !mountedRef.current) return;

    const tasksList = tasksRes.status === 'fulfilled' ? tasksRes.value.data || [] : [];
    const rankedList = rankedRes.status === 'fulfilled' ? rankedRes.value.data || [] : [];
    const runInfo = runRes.status === 'fulfilled' ? runRes.value.data || null : null;
    const workload = workloadRes.status === 'fulfilled' ? workloadRes.value.data || null : null;
    const planResult = planRes.status === 'fulfilled' ? planRes.value : null;

    const list = buildWorkspaceNotifications({
      tasks: tasksList,
      rankedList,
      runInfo,
      workload,
      plan: planResult?.plan || null,
      planDate: planResult?.date || null,
    });
    setNotifications(list);
  };

  useEffect(() => {
    mountedRef.current = true;
    loadNotifications();
    const interval = setInterval(loadNotifications, NOTIFICATION_POLL_MS);
    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
      clearInterval(interval);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (completionTick === handledTickRef.current) return;
    handledTickRef.current = completionTick;
    loadNotifications();
  }, [completionTick]);

  const handleRunPipeline = () => {
    if (!isPipelineRunning) startPipeline();
  };

  const pageTitle = PAGE_TITLES[location.pathname] || 'Dashboard';

  const noticeIsError = notice?.type === 'error';
  const NoticeIcon = noticeIsError ? XCircle : CheckCircle2;
  const noticeClass = noticeIsError
    ? 'border-rose-500/30 bg-rose-950/90 text-rose-200'
    : 'border-emerald-500/30 bg-emerald-950/90 text-emerald-200';

  return (
    <>
      <header className="sticky top-0 z-30 flex items-center justify-between gap-4 px-5 py-3 bg-[#0a0e17]/90 backdrop-blur-md border-b border-[#1e293b]">
        {/* Left: Mobile Toggle & Breadcrumbs */}
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onMenuClick}
            className="rounded-md p-1.5 md:hidden text-slate-400 hover:text-white hover:bg-slate-800/50"
            aria-label="Toggle navigation menu"
          >
            <Menu className="h-4.5 w-4.5" />
          </button>

          <div className="flex items-center gap-2 min-w-0">
            <span className="font-mono text-[10px] tracking-wider uppercase text-slate-500 hidden sm:block">
              WORKSPACE
            </span>
            <span className="hidden sm:block text-slate-600 text-xs">/</span>
            <span className="text-sm font-semibold text-white tracking-tight truncate">
              {pageTitle}
            </span>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase font-semibold ${
                isPipelineRunning
                  ? 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/30 shadow-[0_0_10px_rgba(0,210,255,0.2)]'
                  : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isPipelineRunning ? 'bg-cyan-400 animate-ping' : 'bg-emerald-400'
                }`}
              />
              {isPipelineRunning ? 'Syncing' : 'Ready'}
            </span>
          </div>
        </div>

        {/* Center: Command Palette Search */}
        <form
          onSubmit={handleSearchSubmit}
          className="hidden md:flex flex-1 max-w-sm items-center gap-2 rounded-md px-3 py-1.5 bg-[#0f172a] border border-[#1e293b] focus-within:border-cyan-500 focus-within:ring-1 focus-within:ring-cyan-500/40 transition-all"
        >
          <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          <input
            type="search"
            value={searchVal}
            onChange={(e) => setSearchVal(e.target.value)}
            placeholder="Search tasks, assignees, or channels..."
            aria-label="Search tasks"
            className="w-full bg-transparent border-0 outline-none text-xs text-slate-200 placeholder:text-slate-500"
          />
          <kbd className="hidden lg:inline-flex items-center px-1.5 py-0.2 text-[9px] font-mono text-slate-400 bg-slate-800 border border-slate-700 rounded">
            ↵ Enter
          </kbd>
        </form>

        {/* Right: Actions */}
        <div className="flex items-center gap-2.5">
          {/* Status badge notice */}
          {notice && (
            <span
              className={`hidden lg:flex items-center gap-1.5 text-xs font-mono animate-fade-in-up ${
                noticeIsError ? 'text-rose-400' : 'text-emerald-400'
              }`}
            >
              <NoticeIcon className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate max-w-[180px]">{notice.message}</span>
            </span>
          )}

          {/* Theme Switcher Toggle */}
          <button
            type="button"
            onClick={toggleTheme}
            className="p-2 rounded-md bg-[#0f172a] border border-[#1e293b] text-slate-300 hover:text-white hover:border-slate-700 transition-colors flex items-center justify-center group"
            title={theme === 'dark' ? 'Switch to White Theme' : 'Switch to Dark Theme'}
            aria-label="Toggle Theme"
          >
            {theme === 'dark' ? (
              <Sun className="h-4 w-4 text-amber-400 group-hover:rotate-45 transition-transform duration-300" />
            ) : (
              <Moon className="h-4 w-4 text-sky-500 group-hover:-rotate-12 transition-transform duration-300" />
            )}
          </button>

          {/* Notifications Trigger */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setShowNotifications(!showNotifications)}
              className="relative p-2 rounded-md bg-[#0f172a] border border-[#1e293b] text-slate-300 hover:text-white hover:border-slate-700 transition-colors"
              title="Workspace Alerts"
              aria-label={`Workspace alerts (${notifications.length} active)`}
              aria-expanded={showNotifications}
            >
              <Bell className="h-4 w-4" />
              {notifications.length > 0 && (
                <span className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-rose-500 ring-2 ring-[#0a0e17] animate-pulse" />
              )}
            </button>

            {/* Notifications Dropdown Panel */}
            {showNotifications && (
              <div
                className="absolute right-0 mt-2 w-80 rounded-md p-3.5 bg-[#0f172a] border border-[#1e293b] shadow-2xl shadow-black/80 z-50 animate-scale-in"
              >
                <div className="flex items-center justify-between pb-2.5 mb-2.5 border-b border-[#1e293b]">
                  <div className="flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full bg-cyan-400 shadow-[0_0_8px_rgba(0,210,255,0.8)]" />
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-200 font-mono">
                      Workspace Alerts
                    </span>
                  </div>
                  <span className="text-[10px] font-mono text-cyan-400 bg-cyan-950/60 px-2 py-0.5 rounded border border-cyan-800/40">
                    {notifications.length} active
                  </span>
                </div>

                <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                  {notifications.length === 0 ? (
                    <p className="text-xs text-slate-500 text-center py-6 font-mono">
                      All clear. No active alerts.
                    </p>
                  ) : (
                    notifications.map((n) => {
                      let badgeDot = 'bg-rose-500';
                      let containerBg = 'bg-rose-950/20 border-rose-900/30 text-rose-300';
                      if (n.type === 'warning') {
                        badgeDot = 'bg-amber-400';
                        containerBg = 'bg-amber-950/20 border-amber-900/30 text-amber-300';
                      } else if (n.type === 'success') {
                        badgeDot = 'bg-emerald-400';
                        containerBg = 'bg-emerald-950/20 border-emerald-900/30 text-emerald-300';
                      } else if (n.type === 'upcoming') {
                        badgeDot = 'bg-cyan-400';
                        containerBg = 'bg-cyan-950/20 border-cyan-900/30 text-cyan-300';
                      }

                      return (
                        <div
                          key={n.id}
                          className={`rounded-md p-2.5 flex items-start gap-2.5 border transition-all ${containerBg}`}
                        >
                          <span className={`h-2 w-2 rounded-full mt-1 shrink-0 ${badgeDot}`} />
                          <div className="min-w-0">
                            <p className="text-xs font-medium text-slate-100 truncate">
                              {n.title}
                            </p>
                            <p className="text-[11px] text-slate-400 mt-0.5 leading-snug">
                              {n.desc}
                            </p>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Run Pipeline Primary CTA */}
          <button
            type="button"
            onClick={handleRunPipeline}
            disabled={isPipelineRunning}
            className="btn-primary inline-flex items-center gap-2 px-3.5 py-1.5 rounded-md text-xs font-semibold text-white bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 border border-cyan-400/30 shadow-md shadow-cyan-600/20 active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
          >
            {isPipelineRunning ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin text-white" />
                <span className="font-mono text-[11px] uppercase tracking-wider">
                  Syncing...
                </span>
              </>
            ) : (
              <>
                <Play className="h-3 w-3 fill-white text-white" />
                <span>Sync Tasks</span>
              </>
            )}
          </button>
        </div>
      </header>

      {/* Global Toast Notice */}
      {notice && (
        <div
          role="status"
          className={`fixed right-4 top-16 z-50 flex items-start gap-2.5 rounded-md border px-3.5 py-2.5 text-xs shadow-xl backdrop-blur-xl sm:max-w-md animate-fade-in-up ${noticeClass}`}
        >
          <NoticeIcon className="mt-0.5 h-4 w-4 shrink-0" />
          <span className="leading-snug text-slate-100">{notice.message}</span>
        </div>
      )}
    </>
  );
}
