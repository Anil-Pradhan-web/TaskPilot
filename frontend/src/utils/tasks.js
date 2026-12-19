import { getInitials } from './format';
import { getPlatformMeta, normalizePlatform } from '../constants/platforms';

export const UNASSIGNED_LABEL = 'Unassigned';
export const UNASSIGNED_FILTER_VALUE = '__unassigned__';

const UNASSIGNED_SENTINELS = new Set(['', 'null', 'none', 'undefined', 'unassigned', 'n/a']);

export function normalizeAssignee(value) {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  if (!text || UNASSIGNED_SENTINELS.has(text.toLowerCase())) return null;
  return text;
}

export function resolveAssignee(value, usersByKey = {}) {
  const raw = normalizeAssignee(value);
  if (!raw) {
    return {
      raw: null,
      name: UNASSIGNED_LABEL,
      initials: 'UN',
      unassigned: true,
      user: null,
    };
  }
  const user = usersByKey?.[raw.toLowerCase()] || null;
  const name = user?.name || raw;
  return {
    raw,
    name,
    initials: getInitials(name),
    unassigned: false,
    user,
  };
}

export function getAssigneeFilterValue(value) {
  const normalized = normalizeAssignee(value);
  return normalized ? normalized.toLowerCase() : UNASSIGNED_FILTER_VALUE;
}

export function getTaskId(task) {
  return task?.master_task_id || task?.task_id || task?.id || '';
}

export function getTaskShortId(task) {
  const id = String(getTaskId(task) || '');
  return id ? id.replace(/-/g, '').slice(0, 6).toUpperCase() : 'UNKNOWN';
}

export function getTaskPlatforms(task) {
  const list =
    task?.source_platforms ||
    task?.platforms ||
    task?.sources ||
    (task?.source ? [task.source] : []);
  const seen = new Set();
  const result = [];
  (Array.isArray(list) ? list : []).forEach((platform) => {
    const normalized = normalizePlatform(platform);
    if (!normalized || seen.has(normalized)) return;
    seen.add(normalized);
    result.push(normalized);
  });
  return result;
}

export function getPlatformLabels(task) {
  return getTaskPlatforms(task).map((platform) => getPlatformMeta(platform).label);
}
