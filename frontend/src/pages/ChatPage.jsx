import { useEffect, useRef, useState } from 'react';
import {
  Send,
  MessageSquare,
  User,
  Bell,
  CheckCircle2,
  Circle,
  Clock,
  AlertOctagon,
  Plus,
  X,
  Loader2,
} from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  sendChatMessage,
  getApiErrorMessage,
  getTasks,
  getLatestPipelineRun,
  updateTaskStatus,
} from '../services/api';
import { usePipeline } from '../context/PipelineContext';
import LoadingSpinner from '../components/common/LoadingSpinner';
import RefreshErrorBanner from '../components/common/RefreshErrorBanner';
import TaskDetail from '../components/tasks/TaskDetail';
import { DEFAULT_USER_ID, CHAT_HISTORY_LIMIT } from '../constants/app';
import { CHAT_STORAGE_KEY, QUICK_PROMPTS, INJECT_SOURCES, INJECT_PRIORITIES } from '../constants/chat';
import { isActiveStatus, isCompletedStatus, normalizeTaskStatus } from '../constants/tasks';
import { getPriorityBand } from '../constants/priority';
import { getTodayStr, formatTime } from '../utils/date';
import { resolveTodayOrLatestPlan } from '../utils/plans';
import { getTaskId } from '../utils/tasks';
import { formatEnumLabel } from '../utils/format';

const loadStoredMessages = () => {
  try {
    const raw = window.localStorage.getItem(CHAT_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (message) =>
          message &&
          (message.role === 'user' || message.role === 'assistant') &&
          typeof message.content === 'string'
      )
      .slice(-CHAT_HISTORY_LIMIT)
      .map((message, index) => ({
        id: message.id || `stored-${index}`,
        role: message.role,
        content: message.content,
        timestamp: message.timestamp || new Date().toISOString(),
      }));
  } catch {
    return [];
  }
};

const buildMessageId = (role) =>
  `${role}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

export default function ChatPage() {
  const { completionTick, notifyWorkspaceChanged } = usePipeline();
  const handledTickRef = useRef(completionTick);
  const requestIdRef = useRef(0);
  const mountedRef = useRef(true);

  const [messages, setMessages] = useState(loadStoredMessages);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const scrollRef = useRef(null);

  // Quick urgent task injection state
  const [injectTitle, setInjectTitle] = useState('');
  const [injectSource, setInjectSource] = useState('incident');
  const [injectPriority, setInjectPriority] = useState('critical');
  const [injectAssignee, setInjectAssignee] = useState('');
  const [injectDeadline, setInjectDeadline] = useState('');
  const [injectEstimatedHours, setInjectEstimatedHours] = useState('');

  // Right panel workspace state
  const [reminderPlan, setReminderPlan] = useState(null);
  const [tasksList, setTasksList] = useState([]);
  const [latestRun, setLatestRun] = useState(null);
  const [loadingTelemetry, setLoadingTelemetry] = useState(true);
  const [workspaceError, setWorkspaceError] = useState(null);
  const [taskActionError, setTaskActionError] = useState(null);
  const [togglingTaskId, setTogglingTaskId] = useState(null);
  const [selectedTask, setSelectedTask] = useState(null);

  const loadWorkspaceData = async () => {
    const requestId = ++requestIdRef.current;
    const [planRes, tasksRes, runRes] = await Promise.allSettled([
      resolveTodayOrLatestPlan(getTodayStr()),
      getTasks(),
      getLatestPipelineRun(),
    ]);

    if (requestId !== requestIdRef.current || !mountedRef.current) return false;

    let failed = false;
    if (planRes.status === 'fulfilled') {
      setReminderPlan(planRes.value.plan || null);
    } else {
      failed = true;
    }
    if (tasksRes.status === 'fulfilled') {
      setTasksList(tasksRes.value.data || []);
    } else {
      failed = true;
    }
    if (runRes.status === 'fulfilled') {
      setLatestRun(runRes.value.data || null);
    } else {
      failed = true;
    }
    setWorkspaceError(
      failed ? 'Unable to refresh schedule, tasks, or pipeline status.' : null
    );
    setLoadingTelemetry(false);
    return !failed;
  };

  useEffect(() => {
    mountedRef.current = true;
    loadWorkspaceData();
    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (completionTick === handledTickRef.current) return;
    handledTickRef.current = completionTick;
    loadWorkspaceData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [completionTick]);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        CHAT_STORAGE_KEY,
        JSON.stringify(messages.slice(-CHAT_HISTORY_LIMIT))
      );
    } catch {
      // Storage may be unavailable (private mode/quota); chat still works in memory.
    }
  }, [messages]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, sending]);

  const handleSend = async (messageText = null, structuredPayload = {}) => {
    const textToSend = (messageText ?? input).trim();
    if (!textToSend || sending) return false;
    setError(null);

    const isInject = structuredPayload.mode === 'inject';
    const displayLabel = isInject
      ? `Report [${(structuredPayload.priority || 'high').toUpperCase()} · ${(structuredPayload.source || 'incident').toUpperCase()}]: ${textToSend}`
      : textToSend;

    setMessages((prev) => [
      ...prev,
      {
        id: buildMessageId('user'),
        role: 'user',
        content: displayLabel,
        timestamp: new Date().toISOString(),
      },
    ]);
    if (!messageText) setInput('');
    setSending(true);

    try {
      const res = await sendChatMessage(textToSend, {
        user_id: DEFAULT_USER_ID,
        ...structuredPayload,
      });
      const reply = res.data?.reply || res.data?.message || 'Done.';
      if (mountedRef.current) {
        setMessages((prev) => [
          ...prev,
          {
            id: buildMessageId('assistant'),
            role: 'assistant',
            content: reply,
            timestamp: new Date().toISOString(),
          },
        ]);
      }
      const injected = isInject || Boolean(res.data?.injected);
      if (injected) {
        notifyWorkspaceChanged('Incident added — priorities and schedule updated.');
      }
      await loadWorkspaceData();
      return true;
    } catch (err) {
      if (mountedRef.current) setError(getApiErrorMessage(err));
      return false;
    } finally {
      if (mountedRef.current) setSending(false);
    }
  };

  const handleStructuredInject = async (e) => {
    e.preventDefault();
    const title = injectTitle.trim();
    if (!title || sending) return;

    let estimatedHours;
    if (injectEstimatedHours !== '') {
      estimatedHours = Number(injectEstimatedHours);
      if (!Number.isFinite(estimatedHours) || estimatedHours < 0.25 || estimatedHours > 100) {
        setError('Estimated hours must be between 0.25 and 100.');
        return;
      }
    }

    const payload = {
      mode: 'inject',
      title,
      description: title,
      source: injectSource,
      priority: injectPriority,
      assignee: injectAssignee.trim() || undefined,
      deadline: injectDeadline || undefined,
      estimated_hours: estimatedHours,
    };

    const ok = await handleSend(title, payload);
    if (ok) {
      setInjectTitle('');
      setInjectAssignee('');
      setInjectDeadline('');
      setInjectEstimatedHours('');
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleToggleTask = async (taskId, currentStatus) => {
    if (togglingTaskId) return;
    const nextStatus = isCompletedStatus(currentStatus) ? 'open' : 'done';
    setTogglingTaskId(taskId);
    setTaskActionError(null);
    try {
      await updateTaskStatus(taskId, nextStatus);
      notifyWorkspaceChanged('Task status updated.');
      await loadWorkspaceData();
    } catch (err) {
      if (mountedRef.current) setTaskActionError(getApiErrorMessage(err));
    } finally {
      if (mountedRef.current) setTogglingTaskId(null);
    }
  };

  const handleTaskUpdated = async () => {
    notifyWorkspaceChanged('Task updated.');
    await loadWorkspaceData();
  };

  const scheduledTasks = (reminderPlan?.time_slots || []).filter((s) => s.task_id);
  const taskById = new Map(tasksList.map((task) => [getTaskId(task), task]));
  const taskStatusMap = {};
  tasksList.forEach((task) => {
    taskStatusMap[getTaskId(task)] = task.status;
  });

  const liveRun = latestRun?.latest_run;
  const runStatus = String(liveRun?.status || '').toLowerCase();
  const isSynced = runStatus === 'completed' || runStatus === 'done';
  const activeTasks = tasksList.filter((task) => isActiveStatus(task.status));
  const openCount = activeTasks.length;
  const criticalCount = activeTasks.filter(
    (task) => getPriorityBand(task).key === 'critical'
  ).length;
  const highCount = activeTasks.filter((task) => getPriorityBand(task).key === 'high').length;

  return (
    <div className="space-y-4 animate-fade-in-up">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[#1e293b]">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="h-2 w-2 rounded-full bg-cyan-400 shadow-[0_0_8px_rgba(0,210,255,0.8)]" />
            <span className="font-mono text-[10px] tracking-wider uppercase text-cyan-400 font-semibold">
              INCIDENT DESK
            </span>
          </div>
          <h1 className="text-2xl font-bold text-white tracking-tight">
            Incident & Task Desk
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Report urgent issues to update priorities and schedules automatically, or ask about current tasks and deadlines.
          </p>
        </div>
      </div>

      {/* Main Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start" style={{ minHeight: 'calc(100vh - 11rem)' }}>

        {/* ── Left Column: Urgent Issue Form + Task Assistant ── */}
        <div className="lg:col-span-8 flex flex-col gap-4 h-full">

          {/* Quick Urgent Issue Form */}
          <form
            onSubmit={handleStructuredInject}
            className="cockpit-card p-4 bg-[#0f172a] border border-[#1e293b] shadow-xl space-y-3"
          >
            <div className="flex items-center gap-2 border-b border-[#1e293b] pb-2">
              <AlertOctagon className="h-4 w-4 text-rose-400" />
              <span className="font-mono text-[11px] uppercase tracking-wider text-white font-semibold">
                Report Urgent Task / Incident
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
              <input
                type="text"
                value={injectTitle}
                onChange={(e) => setInjectTitle(e.target.value)}
                placeholder="Describe urgent issue (e.g. Payment checkout returning 503)..."
                aria-label="Urgent issue title"
                disabled={sending}
                className="sm:col-span-6 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-3 py-2 text-xs text-white placeholder:text-slate-500 outline-none disabled:opacity-60"
              />

              <select
                value={injectSource}
                onChange={(e) => setInjectSource(e.target.value)}
                aria-label="Issue source"
                disabled={sending}
                className="sm:col-span-3 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs font-mono text-slate-200 outline-none cursor-pointer disabled:opacity-60"
              >
                {INJECT_SOURCES.map((source) => (
                  <option key={source.value} value={source.value}>
                    {source.label}
                  </option>
                ))}
              </select>

              <select
                value={injectPriority}
                onChange={(e) => setInjectPriority(e.target.value)}
                aria-label="Issue priority"
                disabled={sending}
                className="sm:col-span-3 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs font-mono text-slate-200 outline-none cursor-pointer disabled:opacity-60"
              >
                {INJECT_PRIORITIES.map((priority) => (
                  <option key={priority.value} value={priority.value}>
                    {priority.label}
                  </option>
                ))}
              </select>

              <input
                type="text"
                value={injectAssignee}
                onChange={(e) => setInjectAssignee(e.target.value)}
                placeholder="Assignee (optional)"
                aria-label="Issue assignee"
                disabled={sending}
                className="sm:col-span-5 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs text-white placeholder:text-slate-500 outline-none disabled:opacity-60"
              />

              <input
                type="date"
                value={injectDeadline}
                onChange={(e) => setInjectDeadline(e.target.value)}
                aria-label="Issue deadline"
                title="Deadline (optional)"
                disabled={sending}
                style={{ colorScheme: 'dark' }}
                className="sm:col-span-4 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs text-slate-200 outline-none disabled:opacity-60"
              />

              <input
                type="number"
                min="0.25"
                max="100"
                step="0.25"
                value={injectEstimatedHours}
                onChange={(e) => setInjectEstimatedHours(e.target.value)}
                placeholder="Est. hours"
                aria-label="Estimated hours"
                disabled={sending}
                className="sm:col-span-3 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs text-white placeholder:text-slate-500 outline-none disabled:opacity-60"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-[11px] text-slate-400">
                Adds the issue immediately, updates priority rankings, and fits it into the schedule.
              </span>
              <button
                type="submit"
                disabled={sending || !injectTitle.trim()}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded text-xs font-semibold bg-rose-600 hover:bg-rose-500 disabled:opacity-50 disabled:cursor-not-allowed text-white transition-all cursor-pointer active:scale-95 shrink-0"
              >
                {sending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Plus className="h-3.5 w-3.5" />
                )}
                Add & Prioritize
              </button>
            </div>
          </form>

          {/* Task Assistant Panel */}
          <div className="flex-1 flex flex-col cockpit-card bg-[#0f172a] border border-[#1e293b] shadow-xl overflow-hidden" style={{ minHeight: '420px', maxHeight: '540px' }}>
            <div className="flex items-center gap-3 px-4 py-2.5 shrink-0 bg-[#090d16] border-b border-[#1e293b]">
              <span
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase font-semibold ${
                  sending
                    ? 'text-cyan-400 bg-cyan-950/60 border border-cyan-800/40'
                    : 'text-emerald-400 bg-emerald-950/60 border border-emerald-800/40'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full animate-pulse ${
                    sending ? 'bg-cyan-400' : 'bg-emerald-400'
                  }`}
                />
                {sending ? 'PROCESSING' : 'READY'}
              </span>
              <span className="font-mono text-xs text-slate-300 font-semibold">
                Task Assistant
              </span>
            </div>

            {/* Messages Feed */}
            <div
              ref={scrollRef}
              className="flex-1 overflow-y-auto p-4 space-y-3.5 bg-[#090d16]"
            >
              {messages.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center p-6 space-y-4">
                  <div className="h-11 w-11 rounded-lg bg-cyan-950/60 border border-cyan-800/40 flex items-center justify-center">
                    <MessageSquare className="h-5 w-5 text-cyan-400" />
                  </div>

                  <div className="text-center max-w-md">
                    <h4 className="text-sm font-semibold text-white mb-1">
                      Quick Workspace Lookup
                    </h4>
                    <p className="text-xs text-slate-400 leading-relaxed">
                      Check top priorities, tasks needing details, blocked items, today&apos;s plan, or use <code className="text-cyan-400">/inject &lt;task&gt;</code>.
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2 justify-center max-w-xl mx-auto">
                    {QUICK_PROMPTS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={sending}
                        onClick={() => handleSend(q)}
                        className="px-3 py-1.5 rounded bg-[#0f172a] border border-[#1e293b] text-xs font-mono text-cyan-300 hover:bg-[#162032] hover:border-cyan-500/40 transition-all cursor-pointer active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="space-y-3.5">
                  {messages.map((m) => {
                    const isUser = m.role === 'user';
                    return (
                      <div
                        key={m.id}
                        className={`flex items-start gap-2.5 animate-scale-in ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
                      >
                        <span
                          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded ${
                            isUser
                              ? 'bg-cyan-600 text-white'
                              : 'bg-[#111827] border border-[#1e293b] text-cyan-400'
                          }`}
                        >
                          {isUser ? <User className="h-3.5 w-3.5" /> : <MessageSquare className="h-3.5 w-3.5" />}
                        </span>

                        <div
                          className={`max-w-[82%] rounded-lg px-3.5 py-2.5 text-xs leading-relaxed shadow-sm ${
                            isUser
                              ? 'bg-cyan-950/60 text-cyan-100 rounded-tr-none border border-cyan-800/40'
                              : 'bg-[#111827] text-slate-200 rounded-tl-none border border-[#1e293b]'
                          }`}
                        >
                          {isUser ? (
                            <span className="font-mono text-[11px] whitespace-pre-wrap">{m.content}</span>
                          ) : (
                            <div className="prose prose-invert prose-xs max-w-none text-slate-200">
                              <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                            </div>
                          )}
                          <p className="font-mono mt-1.5 text-[9px] uppercase tracking-wider text-slate-500">
                            {isUser ? 'YOU' : 'TASKPILOT'} · {formatTime(m.timestamp, '—')}
                          </p>
                        </div>
                      </div>
                    );
                  })}

                  {sending && (
                    <div className="flex items-start gap-2.5 animate-scale-in">
                      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded bg-[#111827] border border-[#1e293b] text-cyan-400">
                        <MessageSquare className="h-3.5 w-3.5" />
                      </span>
                      <div className="rounded-lg px-3.5 py-2 bg-[#111827] border border-[#1e293b] rounded-tl-none">
                        <span className="font-mono text-[10px] text-cyan-400 animate-pulse">
                          UPDATING...
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            {error && (
              <div
                role="alert"
                className="shrink-0 flex items-start justify-between gap-2 px-4 py-2 text-xs font-semibold bg-rose-950/60 border-t border-rose-800/40 text-rose-300"
              >
                <span className="leading-snug">{error}</span>
                <button
                  type="button"
                  onClick={() => setError(null)}
                  className="rounded p-0.5 text-rose-300 hover:bg-rose-900/50 cursor-pointer shrink-0"
                  aria-label="Dismiss error"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="shrink-0 flex items-center gap-2 p-3 bg-[#0f172a] border-t border-[#1e293b]">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Ask about priorities, tasks, schedule, or type '/inject <urgent task>'..."
                aria-label="Message Task Assistant"
                disabled={sending}
                className="flex-1 bg-[#090d16] border border-[#1e293b] rounded px-3.5 py-2 text-xs text-white placeholder:text-slate-500 outline-none focus:border-cyan-400 transition-colors disabled:opacity-60"
              />

              <button
                type="button"
                onClick={() => handleSend()}
                disabled={sending || !input.trim()}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded transition-all active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed bg-cyan-600 hover:bg-cyan-500 text-white cursor-pointer"
                title="Send"
                aria-label="Send message"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* ── Right Column: Today's Schedule + Overview ── */}
        <div className="lg:col-span-4 flex flex-col h-full cockpit-card bg-[#0f172a] border border-[#1e293b] shadow-xl overflow-hidden">
          <div className="px-4 py-2.5 shrink-0 bg-[#090d16] border-b border-[#1e293b] flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
              SCHEDULED FOCUS
            </span>
            <span className="h-1.5 w-1.5 rounded-full bg-cyan-400 shadow-[0_0_6px_rgba(0,210,255,0.8)]" />
          </div>

          <div className="flex-1 overflow-y-auto space-y-4 p-4 bg-[#090d16]">
            {workspaceError && (
              <RefreshErrorBanner
                message={workspaceError}
                onRetry={loadWorkspaceData}
                onDismiss={() => setWorkspaceError(null)}
              />
            )}

            {taskActionError && (
              <div
                role="alert"
                className="flex items-start justify-between gap-2 rounded border border-rose-800/40 bg-rose-950/40 px-3 py-2 text-[11px] text-rose-200"
              >
                <span className="leading-snug">{taskActionError}</span>
                <button
                  type="button"
                  onClick={() => setTaskActionError(null)}
                  className="rounded p-0.5 text-rose-300 hover:bg-rose-900/50 cursor-pointer shrink-0"
                  aria-label="Dismiss task update error"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div>
              <div className="flex items-center justify-between mb-2.5">
                <div className="flex items-center gap-2">
                  <Bell className="h-3.5 w-3.5 text-cyan-400" />
                  <p className="font-mono text-[10px] uppercase tracking-wider text-slate-300 font-semibold">
                    UPCOMING BLOCKS
                  </p>
                </div>
                {reminderPlan?.plan_date && (
                  <span className="font-mono text-[9px] text-cyan-400">
                    {reminderPlan.plan_date}
                  </span>
                )}
              </div>

              {loadingTelemetry ? (
                <div className="flex justify-center py-6"><LoadingSpinner /></div>
              ) : scheduledTasks.length === 0 ? (
                <div className="text-center py-5 bg-[#0f172a] rounded border border-[#1e293b] p-3">
                  <p className="text-xs font-semibold text-slate-300">No scheduled tasks</p>
                  <p className="text-[10px] mt-0.5 text-slate-500">
                    Sync tasks to populate your daily schedule.
                  </p>
                </div>
              ) : (
                <div className="space-y-2">
                  {scheduledTasks.map((slot, idx) => {
                    const currentStatus = taskStatusMap[slot.task_id] || 'open';
                    const isCompleted = isCompletedStatus(currentStatus);
                    const isToggling = togglingTaskId === slot.task_id;
                    const matchedTask = taskById.get(slot.task_id);
                    const slotTitle = slot.title || matchedTask?.title || 'Scheduled task';
                    return (
                      <div
                        key={`${slot.task_id}-${idx}`}
                        className={`rounded p-2.5 transition-all duration-150 border ${
                          isCompleted
                            ? 'bg-[#0f172a]/50 border-[#1e293b] opacity-60'
                            : 'bg-[#0f172a] border-[#1e293b] hover:border-slate-600'
                        }`}
                      >
                        <div className="flex items-start gap-2">
                          <button
                            type="button"
                            onClick={() => handleToggleTask(slot.task_id, currentStatus)}
                            disabled={isToggling}
                            className="mt-0.5 transition-colors cursor-pointer text-slate-500 hover:text-cyan-400 disabled:cursor-not-allowed disabled:opacity-60"
                            title={
                              isToggling
                                ? 'Updating task status...'
                                : isCompleted
                                  ? `Reopen ${slotTitle}`
                                  : `Mark ${slotTitle} done`
                            }
                            aria-label={
                              isCompleted
                                ? `Reopen task ${slotTitle}`
                                : `Mark task ${slotTitle} as done`
                            }
                            aria-pressed={isCompleted}
                          >
                            {isToggling ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-400" />
                            ) : isCompleted ? (
                              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                            ) : (
                              <Circle className="h-3.5 w-3.5 text-slate-500" />
                            )}
                          </button>
                          <div className="flex-1 min-w-0">
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedTask(
                                  matchedTask || { id: slot.task_id, title: slotTitle }
                                );
                              }}
                              className={`text-xs font-medium block text-left leading-snug hover:text-cyan-300 transition-colors cursor-pointer ${
                                isCompleted ? 'line-through text-slate-500' : 'text-slate-200'
                              }`}
                            >
                              {slotTitle}
                            </button>
                            <span className="flex items-center gap-1 mt-1 font-mono text-[9px] text-slate-500">
                              <Clock className="h-3 w-3 text-cyan-400" />
                              <span>{slot.start_time} - {slot.end_time}</span>
                              <span className="ml-1 uppercase">
                                · {formatEnumLabel(normalizeTaskStatus(currentStatus))}
                              </span>
                            </span>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Workspace Summary */}
            <div className="pt-2 border-t border-[#1e293b]">
              <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400 font-semibold mb-2">
                WORKSPACE SUMMARY
              </p>
              <div className="space-y-1.5 font-mono text-[10px] leading-relaxed text-slate-400">
                <p>
                  <span className="text-cyan-400">Status:</span>{' '}
                  {isSynced ? 'Synced & Up to Date' : formatEnumLabel(runStatus || 'Ready')}
                </p>
                <p>
                  <span className="text-emerald-400">Open Tasks:</span>{' '}
                  {openCount} active out of {tasksList.length} total
                </p>
                <p>
                  <span className={criticalCount > 0 ? 'text-rose-400' : 'text-cyan-400'}>Critical:</span>{' '}
                  {criticalCount} urgent item{criticalCount === 1 ? '' : 's'}
                </p>
                <p>
                  <span className={highCount > 0 ? 'text-amber-400' : 'text-cyan-400'}>High Priority:</span>{' '}
                  {highCount} item{highCount === 1 ? '' : 's'}
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Task Detail Modal */}
      {selectedTask && (
        <TaskDetail
          task={selectedTask}
          tasks={tasksList}
          onClose={() => setSelectedTask(null)}
          onTaskUpdated={handleTaskUpdated}
        />
      )}
    </div>
  );
}
