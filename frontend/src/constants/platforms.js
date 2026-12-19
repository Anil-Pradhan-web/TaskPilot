import { formatEnumLabel } from '../utils/format';

const PLATFORM_STYLES = Object.freeze({
  incident: {
    bg: 'rgba(249,115,22,0.08)',
    color: '#fb923c',
    border: 'rgba(249,115,22,0.25)',
  },
  jira: {
    bg: 'rgba(0,210,255,0.08)',
    color: '#38bdf8',
    border: 'rgba(0,210,255,0.25)',
  },
  github: {
    bg: 'rgba(255,255,255,0.06)',
    color: '#e2e8f0',
    border: 'rgba(255,255,255,0.15)',
  },
  slack: {
    bg: 'rgba(245,158,11,0.08)',
    color: '#fbbf24',
    border: 'rgba(245,158,11,0.25)',
  },
  email: {
    bg: 'rgba(239,68,68,0.08)',
    color: '#f87171',
    border: 'rgba(239,68,68,0.25)',
  },
  calendar: {
    bg: 'rgba(16,185,129,0.08)',
    color: '#34d399',
    border: 'rgba(16,185,129,0.25)',
  },
  meeting: {
    bg: 'rgba(99,102,241,0.08)',
    color: '#818cf8',
    border: 'rgba(99,102,241,0.25)',
  },
  manual: {
    bg: 'rgba(148,163,184,0.08)',
    color: '#cbd5e1',
    border: 'rgba(148,163,184,0.2)',
  },
});

const PLATFORM_ALIASES = Object.freeze({
  incidents: 'incident',
  incident: 'incident',
  meetings: 'meeting',
  meeting: 'meeting',
  calendars: 'calendar',
  calendar: 'calendar',
  slack: 'slack',
  github: 'github',
  email: 'email',
  emails: 'email',
  jira: 'jira',
  manual: 'manual',
});

const PLATFORM_LABELS = Object.freeze({
  incident: 'Incident',
  jira: 'Jira',
  github: 'GitHub',
  slack: 'Slack',
  email: 'Email',
  calendar: 'Calendar',
  meeting: 'Meeting',
  manual: 'Manual',
});

const FALLBACK_STYLE = Object.freeze({
  bg: 'rgba(255,255,255,0.04)',
  color: '#94a3b8',
  border: 'rgba(255,255,255,0.08)',
});

export function normalizePlatform(platform) {
  const token = String(platform ?? '').trim().toLowerCase();
  if (!token) return '';
  return PLATFORM_ALIASES[token] || token;
}

export function getPlatformMeta(platform) {
  const key = normalizePlatform(platform);
  const style = PLATFORM_STYLES[key] || FALLBACK_STYLE;
  return {
    key,
    label: PLATFORM_LABELS[key] || formatEnumLabel(platform) || 'Source',
    ...style,
  };
}

export function getPlatformStyle(platform) {
  const meta = getPlatformMeta(platform);
  return { bg: meta.bg, color: meta.color, border: meta.border };
}
