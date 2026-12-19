export const CHAT_STORAGE_KEY = 'taskpilot.chat.messages.v1';

export const QUICK_PROMPTS = Object.freeze([
  'Top priorities',
  'Show deficient quality tasks',
  'Task statistics',
  'Show blocked tasks',
  "What is today's schedule?",
]);

// Keep aligned with backend ALLOWED_INJECT_SOURCES in router_8_chat.py.
export const INJECT_SOURCES = Object.freeze([
  { value: 'incident', label: 'Incident' },
  { value: 'slack', label: 'Slack' },
  { value: 'github', label: 'GitHub' },
  { value: 'email', label: 'Email' },
  { value: 'manual', label: 'Manual' },
]);

export const INJECT_PRIORITIES = Object.freeze([
  { value: 'critical', label: 'P0 Critical' },
  { value: 'high', label: 'P1 High' },
  { value: 'medium', label: 'P2 Medium' },
  { value: 'low', label: 'P3 Low' },
]);
