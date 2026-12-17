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
} from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  sendChatMessage,
  getApiErrorMessage,
  getPlan,
  getPlansList,
  getTasks,
  getLatestPipelineRun,
  updateTaskStatus,
} from '../services/api';
import LoadingSpinner from '../components/common/LoadingSpinner';
import TaskDetail from '../components/tasks/TaskDetail';

export default function ChatPage() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const scrollRef = useRef(null);

  // Quick urgent task injection state
  const [injectTitle, setInjectTitle] = useState('');
  const [injectSource, setInjectSource] = useState('incident');
  const [injectPriority, setInjectPriority] = useState('critical');
  const [injectAssignee, setInjectAssignee] = useState('');

  // Right panel workspace state
  const [reminderPlan, setReminderPlan] = useState(null);
  const [tasksList, setTasksList] = useState([]);
  const [latestRun, setLatestRun] = useState(null);
  const [loadingTelemetry, setLoadingTelemetry] = useState(true);
  const [selectedTask, setSelectedTask] = useState(null);

  const loadWorkspaceData = async () => {
    try {
      const [listRes, tasksRes, runRes] = await Promise.allSettled([
        getPlansList(),
        getTasks(),
        getLatestPipelineRun(),
      ]);

      const dates = listRes.status === 'fulfilled' ? (listRes.value.data || []).slice().sort() : [];
      const fallbackToday = (() => {
        const t = new Date();
        return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
      })();
      const dateToLoad = dates.length > 0 ? dates[dates.length - 1] : fallbackToday;

      try {
        const planRes = await getPlan(dateToLoad);
        setReminderPlan(planRes.data && !planRes.data.not_found ? planRes.data : null);
      } catch {
        setReminderPlan(null);
      }

      if (tasksRes.status === 'fulfilled') {
        setTasksList(tasksRes.value.data || []);
      }
      if (runRes.status === 'fulfilled') {
        setLatestRun(runRes.value.data || null);
      }
    } catch (err) {
      console.error('Failed to load workspace panel:', err);
    } finally {
      setLoadingTelemetry(false);
    }
  };

  useEffect(() => {
    loadWorkspaceData();
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, sending]);

  const handleSend = async (messageText = null, structuredPayload = {}) => {
    const textToSend = (messageText ?? input).trim();
    if (!textToSend || sending) return;
    setError(null);

    const displayLabel = structuredPayload.mode === 'inject'
      ? `Report [${(structuredPayload.priority || 'high').toUpperCase()} · ${(structuredPayload.source || 'incident').toUpperCase()}]: ${textToSend}`
      : textToSend;

    setMessages((prev) => [...prev, { role: 'user', content: displayLabel }]);
    if (!messageText) setInput('');
    setSending(true);

    try {
      const res = await sendChatMessage(textToSend, structuredPayload);
      const reply = res.data?.reply || res.data?.message || 'Done.';
      setMessages((prev) => [...prev, { role: 'assistant', content: reply }]);
      await loadWorkspaceData();
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setSending(false);
    }
  };

  const handleStructuredInject = async (e) => {
    e.preventDefault();
    const title = injectTitle.trim();
    if (!title || sending) return;

    await handleSend(title, {
      mode: 'inject',
      title,
      description: title,
      source: injectSource,
      priority: injectPriority,
      assignee: injectAssignee.trim() || undefined,
    });
    setInjectTitle('');
    setInjectAssignee('');
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleToggleTask = async (taskId, currentStatus) => {
    const nextStatus = currentStatus === 'done' ? 'open' : 'done';
    try {
      await updateTaskStatus(taskId, nextStatus);
      await loadWorkspaceData();
    } catch (err) {
      console.error('Failed to update task:', err);
    }
  };

  const scheduledTasks = (reminderPlan?.time_slots || []).filter((s) => s.task_id);
  const taskStatusMap = {};
  tasksList.forEach((t) => {
    taskStatusMap[t.id] = t.status;
  });

  const liveRun = latestRun?.latest_run;
  const openCount = tasksList.filter((t) => t.status !== 'done' && t.status !== 'completed').length;
  const criticalCount = tasksList.filter((t) => (t.urgency || '').toLowerCase() === 'critical' && t.status !== 'done').length;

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
                disabled={sending}
                className="sm:col-span-5 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-3 py-2 text-xs text-white placeholder:text-slate-500 outline-none"
              />

              <select
                value={injectSource}
                onChange={(e) => setInjectSource(e.target.value)}
                disabled={sending}
                className="sm:col-span-2 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs font-mono text-slate-200 outline-none cursor-pointer"
              >
                <option value="incident">Incident</option>
                <option value="slack">Slack</option>
                <option value="github">GitHub</option>
                <option value="email">Email</option>
                <option value="manual">Manual</option>
              </select>

              <select
                value={injectPriority}
                onChange={(e) => setInjectPriority(e.target.value)}
                disabled={sending}
                className="sm:col-span-3 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs font-mono text-slate-200 outline-none cursor-pointer"
              >
                <option value="critical">P0 Critical</option>
                <option value="high">P1 High</option>
                <option value="medium">P2 Medium</option>
              </select>

              <input
                type="text"
                value={injectAssignee}
                onChange={(e) => setInjectAssignee(e.target.value)}
                placeholder="Assignee"
                disabled={sending}
                className="sm:col-span-2 bg-[#090d16] border border-[#1e293b] focus:border-cyan-400 rounded px-2.5 py-2 text-xs text-white placeholder:text-slate-500 outline-none"
              />
            </div>

            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px] text-slate-400">
                Adds the issue immediately, updates priority rankings, and fits it into the schedule.
              </span>
              <button
                type="submit"
                disabled={sending || !injectTitle.trim()}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded text-xs font-semibold bg-rose-600 hover:bg-rose-500 disabled:opacity-50 disabled:cursor-not-allowed text-white transition-all cursor-pointer active:scale-95 shrink-0"
              >
                <Plus className="h-3.5 w-3.5" />
                Add & Prioritize
              </button>
            </div>
          </form>

          {/* Task Assistant Panel */}
          <div className="flex-1 flex flex-col cockpit-card bg-[#0f172a] border border-[#1e293b] shadow-xl overflow-hidden" style={{ minHeight: '420px', maxHeight: '540px' }}>
            <div className="flex items-center gap-3 px-4 py-2.5 shrink-0 bg-[#090d16] border-b border-[#1e293b]">
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[10px] font-mono tracking-wider uppercase font-semibold text-emerald-400 bg-emerald-950/60 border border-emerald-800/40">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
                READY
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
                    {[
                      'Top priorities',
                      'Show deficient quality tasks',
                      'Task statistics',
                      'Show blocked tasks',
                      "What is today's schedule?",
                    ].map((q) => (
                      <button
                        key={q}
                        onClick={() => handleSend(q)}
                        className="px-3 py-1.5 rounded bg-[#0f172a] border border-[#1e293b] text-xs font-mono text-cyan-300 hover:bg-[#162032] hover:border-cyan-500/40 transition-all cursor-pointer active:scale-95"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="space-y-3.5">
                  {messages.map((m, i) => {
                    const isUser = m.role === 'user';
                    return (
                      <div
                        key={i}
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
                            {isUser ? 'YOU' : 'TASKPILOT'} · {new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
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
              <p className="shrink-0 px-4 py-2 text-xs font-semibold bg-rose-950/60 border-t border-rose-800/40 text-rose-300">
                {error}
              </p>
            )}

            <div className="shrink-0 flex items-center gap-2 p-3 bg-[#0f172a] border-t border-[#1e293b]">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Ask about priorities, tasks, schedule, or type '/inject <urgent task>'..."
                disabled={sending}
                className="flex-1 bg-[#090d16] border border-[#1e293b] rounded px-3.5 py-2 text-xs text-white placeholder:text-slate-500 outline-none focus:border-cyan-400 transition-colors"
              />

              <button
                onClick={() => handleSend()}
                disabled={sending || !input.trim()}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded transition-all active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed bg-cyan-600 hover:bg-cyan-500 text-white cursor-pointer"
                title="Send"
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
                    const isCompleted = currentStatus === 'done';
                    return (
                      <div
                        key={idx}
                        className={`rounded p-2.5 transition-all duration-150 border ${
                          isCompleted
                            ? 'bg-[#0f172a]/50 border-[#1e293b] opacity-60'
                            : 'bg-[#0f172a] border-[#1e293b] hover:border-slate-600'
                        }`}
                      >
                        <div className="flex items-start gap-2">
                          <button
                            onClick={() => handleToggleTask(slot.task_id, currentStatus)}
                            className="mt-0.5 transition-colors cursor-pointer text-slate-500 hover:text-cyan-400"
                            title={isCompleted ? 'Reopen Task' : 'Mark Done'}
                          >
                            {isCompleted
                              ? <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                              : <Circle className="h-3.5 w-3.5 text-slate-500" />
                            }
                          </button>
                          <div className="flex-1 min-w-0">
                            <button
                              onClick={() => {
                                const matched = tasksList.find((t) => t.id === slot.task_id);
                                setSelectedTask(matched || { id: slot.task_id, title: slot.title });
                              }}
                              className={`text-xs font-medium block text-left leading-snug hover:text-cyan-300 transition-colors cursor-pointer ${
                                isCompleted ? 'line-through text-slate-500' : 'text-slate-200'
                              }`}
                            >
                              {slot.title}
                            </button>
                            <span className="flex items-center gap-1 mt-1 font-mono text-[9px] text-slate-500">
                              <Clock className="h-3 w-3 text-cyan-400" />
                              <span>{slot.start_time} - {slot.end_time}</span>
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
                  {liveRun?.status === 'completed' ? 'Synced & Up to Date' : (liveRun?.status || 'Ready')}
                </p>
                <p>
                  <span className="text-emerald-400">Open Tasks:</span>{' '}
                  {openCount} active out of {tasksList.length} total
                </p>
                <p>
                  <span className={criticalCount > 0 ? 'text-rose-400' : 'text-cyan-400'}>Critical:</span>{' '}
                  {criticalCount} urgent item{criticalCount === 1 ? '' : 's'}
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
          onTaskUpdated={loadWorkspaceData}
        />
      )}
    </div>
  );
}
