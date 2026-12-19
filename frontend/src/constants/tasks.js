import { formatEnumLabel } from '../utils/format';

export const TASK_STATUS_OPTIONS = Object.freeze([
  {
    value: 'open',
    label: 'Open',
    color: '#38bdf8',
    bg: 'rgba(0,210,255,0.1)',
    border: 'rgba(0,210,255,0.3)',
  },
  {
    value: 'in_progress',
    label: 'In Progress',
    color: '#fbbf24',
    bg: 'rgba(245,158,11,0.1)',
    border: 'rgba(245,158,11,0.3)',
  },
  {
    value: 'blocked',
    label: 'Blocked',
    color: '#f87171',
    bg: 'rgba(239,68,68,0.1)',
    border: 'rgba(239,68,68,0.3)',
  },
  {
    value: 'done',
    label: 'Done',
    color: '#34d399',
    bg: 'rgba(16,185,129,0.1)',
    border: 'rgba(16,185,129,0.3)',
  },
]);

const STATUS_ALIASES = Object.freeze({
  open: 'open',
  pending: 'open',
  todo: 'open',
  to_do: 'open',
  in_progress: 'in_progress',
  inprogress: 'in_progress',
  in_review: 'in_progress',
  blocked: 'blocked',
  on_hold: 'blocked',
  done: 'done',
  completed: 'done',
  complete: 'done',
  closed: 'done',
  resolved: 'done',
});

const STATUS_BY_VALUE = Object.fromEntries(TASK_STATUS_OPTIONS.map((item) => [item.value, item]));

const UNKNOWN_STATUS_META = Object.freeze({
  value: 'unknown',
  label: 'Unknown',
  color: '#94a3b8',
  bg: 'rgba(148,163,184,0.1)',
  border: 'rgba(148,163,184,0.25)',
});

export function normalizeTaskStatus(status) {
  const token = String(status || 'open')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_');
  return STATUS_ALIASES[token] || token || 'open';
}

export function getStatusMeta(status) {
  const normalized = normalizeTaskStatus(status);
  const known = STATUS_BY_VALUE[normalized];
  if (known) return known;
  if (!status) return STATUS_BY_VALUE.open;
  return {
    ...UNKNOWN_STATUS_META,
    value: normalized,
    label: formatEnumLabel(status),
  };
}

export function getStatusOptionValue(status) {
  const normalized = normalizeTaskStatus(status);
  return STATUS_BY_VALUE[normalized] ? normalized : 'open';
}

export function isCompletedStatus(status) {
  return normalizeTaskStatus(status) === 'done';
}

export function isActiveStatus(status) {
  return !isCompletedStatus(status);
}

export function getStatusFilterValue(status) {
  return normalizeTaskStatus(status);
}
