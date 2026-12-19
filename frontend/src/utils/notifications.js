import { getPriorityBand, getTaskPriorityScore } from '../constants/priority';
import { isActiveStatus, isCompletedStatus } from '../constants/tasks';
import { isWorkloadOverloaded } from '../constants/workload';
import { normalizeAssignee } from './tasks';

const parseTimeToMinutes = (timeStr) => {
  if (!timeStr) return 0;
  const [hours, minutes] = String(timeStr).split(':').map(Number);
  if (!Number.isFinite(hours) || !Number.isFinite(minutes)) return 0;
  return hours * 60 + minutes;
};

const buildOverloadNotificationsFallback = (tasks) => {
  const counts = new Map();
  tasks.forEach((task) => {
    if (!isActiveStatus(task.status)) return;
    const assignee = normalizeAssignee(task.assignee);
    if (!assignee) return;
    const current = counts.get(assignee) || { openTasks: 0, hours: 0 };
    current.openTasks += 1;
    current.hours += Number(task.estimated_hours || 1.0);
    counts.set(assignee, current);
  });

  return [...counts.entries()]
    .filter(([, load]) => isWorkloadOverloaded(load.openTasks, load.hours))
    .map(([assignee, load]) => ({
      id: `overload-${assignee}`,
      type: 'warning',
      title: 'Developer Overload Alert',
      desc: `${assignee} has ${load.openTasks} active tasks (~${load.hours.toFixed(1)}h estimated)`,
    }));
};

export function buildWorkspaceNotifications({
  tasks = [],
  rankedList = [],
  runInfo = null,
  workload = null,
  plan = null,
  planDate = null,
  now = new Date(),
}) {
  const list = [];

  // 1. Pipeline status
  if (runInfo?.latest_run) {
    const runStatus = runInfo.latest_run.status;
    const isSuccess = runStatus === 'completed';
    const isRunning = runStatus === 'running';
    list.push({
      id: 'pipeline',
      type: isSuccess ? 'success' : isRunning ? 'upcoming' : 'error',
      title: `Pipeline ${isSuccess ? 'Completed' : isRunning ? 'Running' : 'Failed'}`,
      desc: `Run ID: ${String(runInfo.latest_run.run_id || runInfo.latest_run.id || '').substring(0, 8)}`,
    });
  }

  // 2. Developer overload alerts from backend workload analytics (with shared-rule fallback)
  const developers = Array.isArray(workload?.developers) ? workload.developers : null;
  if (developers) {
    developers
      .filter((dev) => dev?.overloaded)
      .forEach((dev) => {
        list.push({
          id: `overload-${dev.assignee}`,
          type: 'warning',
          title: 'Developer Overload Alert',
          desc: `${dev.assignee} has ${dev.open_tasks} active tasks (~${Number(dev.estimated_hours || 0).toFixed(1)}h estimated)`,
        });
      });
  } else {
    list.push(...buildOverloadNotificationsFallback(tasks));
  }

  // 3. Active P0/P1 escalations only (never completed tasks)
  tasks.forEach((task) => {
    if (!isActiveStatus(task.status)) return;
    const band = getPriorityBand(task);
    if (band.key === 'moderate') return;
    const score = getTaskPriorityScore(task);
    list.push({
      id: `priority-${task.id}`,
      type: 'critical',
      title: band.key === 'critical' ? 'P0 Critical Escalation' : 'P1 High Priority Escalation',
      desc: score > 0 ? `${task.title} (${score.toFixed(1)}/10)` : task.title,
    });
  });

  // 4. Next upcoming/active scheduled task (or top ranked backlog fallback)
  let foundUpcoming = false;
  if (plan) {
    const slots = plan.time_slots || plan.time_blocks || [];
    const taskSlots = slots.filter((slot) => slot.task_id && (!slot.slot_type || slot.slot_type === 'task'));
    const currentMinutes = now.getHours() * 60 + now.getMinutes();

    if (taskSlots.length > 0) {
      const taskById = new Map(tasks.map((task) => [task.id, task]));
      const isSlotComplete = (slot) => isCompletedStatus(taskById.get(slot.task_id)?.status);

      const upcoming = taskSlots
        .filter((slot) => parseTimeToMinutes(slot.start_time) > currentMinutes && !isSlotComplete(slot))
        .sort((a, b) => parseTimeToMinutes(a.start_time) - parseTimeToMinutes(b.start_time));

      if (upcoming.length > 0) {
        const nextSlot = upcoming[0];
        list.push({
          id: `next-task-${nextSlot.task_id}`,
          type: 'upcoming',
          title: `Next Scheduled Task (${planDate || plan.plan_date})`,
          desc: `[${nextSlot.start_time}] ${nextSlot.title}`,
        });
        foundUpcoming = true;
      } else {
        const ongoing = taskSlots.find(
          (slot) =>
            currentMinutes >= parseTimeToMinutes(slot.start_time) &&
            currentMinutes <= parseTimeToMinutes(slot.end_time) &&
            !isSlotComplete(slot)
        );
        if (ongoing) {
          list.push({
            id: `next-task-${ongoing.task_id}`,
            type: 'upcoming',
            title: `Current Active Task (${planDate || plan.plan_date})`,
            desc: `[${ongoing.start_time} - ${ongoing.end_time}] ${ongoing.title}`,
          });
          foundUpcoming = true;
        }
      }
    }
  }

  if (!foundUpcoming) {
    const activeRanked = rankedList.filter((item) => isActiveStatus(item.status));
    if (activeRanked.length > 0) {
      const top = activeRanked[0];
      list.push({
        id: `next-priority-task-${top.task_id || top.master_task_id || top.id}`,
        type: 'upcoming',
        title: `Top Ranked Backlog Task (#${top.rank || 1})`,
        desc: `${top.title} (${getTaskPriorityScore(top)}/10)`,
      });
    } else {
      const pendingTasks = tasks.filter((task) => isActiveStatus(task.status));
      if (pendingTasks.length > 0) {
        list.push({
          id: `next-priority-task-${pendingTasks[0].id}`,
          type: 'upcoming',
          title: 'Next Open Backlog Task',
          desc: pendingTasks[0].title,
        });
      }
    }
  }

  return list;
}
