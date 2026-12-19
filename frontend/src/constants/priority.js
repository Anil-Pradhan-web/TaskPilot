export const PRIORITY_THRESHOLDS = Object.freeze({
  criticalScore: 8.5,
  highScore: 7.0,
});

export const PRIORITY_BANDS = Object.freeze({
  critical: {
    key: 'critical',
    label: 'P0 - Critical',
    shortLabel: 'Critical Alert',
    color: '#f87171',
    bg: 'rgba(239,68,68,0.12)',
    border: 'rgba(239,68,68,0.3)',
    dot: '#ef4444',
  },
  high: {
    key: 'high',
    label: 'P1 - High',
    shortLabel: 'High Urgency',
    color: '#fbbf24',
    bg: 'rgba(245,158,11,0.12)',
    border: 'rgba(245,158,11,0.3)',
    dot: '#f59e0b',
  },
  moderate: {
    key: 'moderate',
    label: 'P2 - Moderate',
    shortLabel: 'Moderate Urgency',
    color: '#38bdf8',
    bg: 'rgba(0,210,255,0.1)',
    border: 'rgba(0,210,255,0.25)',
    dot: '#38bdf8',
  },
});

export const PRIORITY_BAND_LIST = Object.freeze([
  PRIORITY_BANDS.critical,
  PRIORITY_BANDS.high,
  PRIORITY_BANDS.moderate,
]);

export function getTaskPriorityScore(task) {
  const value = task?.priority_score ?? task?.overall_score ?? task?.score ?? 0;
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : 0;
}

const normaliseUrgency = (value) =>
  String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_');

/**
 * Single source of truth for P0/P1/P2 labels across cards, tables, modals and alerts.
 * Uses backend urgency plus shared score thresholds as a deterministic fallback.
 */
export function getPriorityBand(task) {
  const urgency = normaliseUrgency(task?.urgency);
  const score = getTaskPriorityScore(task);

  if (
    ['critical', 'p0', 'p0_critical', 'sev0', 'sev_0'].includes(urgency) ||
    score >= PRIORITY_THRESHOLDS.criticalScore
  ) {
    return PRIORITY_BANDS.critical;
  }
  if (
    ['high', 'p1', 'p1_high', 'urgent', 'sev1', 'sev_1'].includes(urgency) ||
    score >= PRIORITY_THRESHOLDS.highScore
  ) {
    return PRIORITY_BANDS.high;
  }
  return PRIORITY_BANDS.moderate;
}

export function isHighPriorityTask(task) {
  return getPriorityBand(task).key !== 'moderate';
}
