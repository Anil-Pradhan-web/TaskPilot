import axios from 'axios';

const getBaseURL = () => {
  const url = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8000' : '');
  const cleanUrl = url ? (url.endsWith('/') ? url.slice(0, -1) : url) : '';
  return cleanUrl ? `${cleanUrl}/api/v1` : '/api/v1';
};

const defaultHeaders = import.meta.env.VITE_API_KEY
  ? { 'X-API-Key': import.meta.env.VITE_API_KEY }
  : {};

const API = axios.create({
  baseURL: getBaseURL(),
  timeout: 15000,
  headers: defaultHeaders,
});

export class ApiError extends Error {
  constructor(message, { status = null, code = null, payload = null, cause = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.payload = payload;
    if (cause) this.cause = cause;
  }
}

const extractPayloadDetail = (payload) => {
  if (!payload) return '';
  if (payload.detail) {
    if (Array.isArray(payload.detail)) {
      return payload.detail.map((item) => item?.msg || item?.message || String(item)).join(', ');
    }
    return String(payload.detail);
  }
  if (payload.message) return String(payload.message);
  if (payload.data?.error) return String(payload.data.error);
  return '';
};

export const getApiErrorMessage = (err) => {
  if (!err) return 'Unexpected API error occurred.';
  if (err.name === 'ApiError') return err.message || 'Unexpected API error occurred.';

  const status = err?.status ?? err?.response?.status ?? null;
  const payload = err?.payload ?? err?.response?.data;
  const detail = extractPayloadDetail(payload);

  if (err?.code === 'ECONNABORTED' || err?.code === 'ETIMEDOUT') {
    return 'Backend request timed out. Please try again.';
  }
  if (err?.message === 'Network Error' || err?.code === 'ERR_NETWORK') {
    return 'Cannot reach backend API. Please check that the backend server is running.';
  }
  if (status === 401) return 'API authentication failed. Check your API key.';
  if (status === 429) return 'Rate limit reached. Please wait a moment and try again.';
  if (status >= 500) return 'Backend server error. Check server logs for details.';
  if (status === 404) return detail || 'Requested resource not found on server.';
  if (detail) return detail;
  if (status === 400 || status === 422) return 'The request was rejected. Please check the submitted values.';

  return err?.message || 'Unexpected API error occurred.';
};

const unwrap = (promise) =>
  promise
    .then((res) => {
      const body = res.data;
      if (body?.success === false) {
        const message = extractPayloadDetail(body) || 'Backend request failed.';
        throw new ApiError(message, {
          status: res.status,
          payload: body,
        });
      }
      return body?.data ?? body;
    })
    .catch((err) => {
      if (err instanceof ApiError) throw err;
      if (err?.isAxiosError || err?.response) {
        const payload = err.response?.data ?? null;
        const normalized = new ApiError(getApiErrorMessage(err), {
          status: err.response?.status ?? err.status ?? null,
          code: err.code ?? null,
          payload,
          cause: err,
        });
        throw normalized;
      }
      throw err;
    });

const response = (data) => ({ data });

const normalizeTaskDetail = (raw) => {
  if (!raw || typeof raw !== 'object') return raw;
  if (raw.task && typeof raw.task === 'object') {
    return {
      ...raw.task,
      quality: raw.quality ?? raw.task.quality ?? null,
      priority: raw.priority ?? raw.task.priority ?? null,
      context_links: raw.context_links ?? raw.task.context_links ?? [],
    };
  }
  return {
    ...raw,
    source_platforms:
      raw.source_platforms || raw.platforms || raw.sources || (raw.source ? [raw.source] : []),
    type: raw.type || raw.task_type,
    quality: raw.quality || null,
    priority: raw.priority || null,
    context_links: raw.context_links || [],
  };
};

export const runPipeline = () =>
  unwrap(API.post('/orchestrate/run')).then((data) => {
    if (data?.status === 'failed') {
      throw new ApiError(data.error || `Pipeline failed at ${data.failed_agent || 'unknown stage'}.`, {
        payload: data,
      });
    }
    return response(data);
  });

export const getLatestPipelineRun = () => unwrap(API.get('/orchestrate/latest')).then(response);
export const getPipelineStatus = (runId) =>
  unwrap(API.get(`/orchestrate/status/${encodeURIComponent(runId)}`)).then(response);
export const getQualityReports = () => unwrap(API.get('/quality/reports')).then(response);
export const getRankedTasks = () => unwrap(API.get('/tasks/ranked')).then(response);
export const generatePlan = (data) => unwrap(API.post('/daily-plan', data)).then(response);
export const getPlan = (date) => unwrap(API.get(`/daily-plan/${encodeURIComponent(date)}`)).then(response);
export const getTasks = () =>
  unwrap(API.get('/tasks')).then((data) => response(Array.isArray(data) ? data : data?.tasks || []));
export const getTaskDetail = (id) =>
  unwrap(API.get(`/tasks/${encodeURIComponent(id)}`)).then((data) => response(normalizeTaskDetail(data)));
export const getPlansList = () => unwrap(API.get('/daily-plans')).then(response);
export const getUsers = () => unwrap(API.get('/users')).then(response);
export const getWorkloadAnalytics = () => unwrap(API.get('/tasks/analytics/workload')).then(response);
export const updateTaskStatus = (id, status) =>
  unwrap(API.post(`/tasks/${encodeURIComponent(id)}/status`, { status })).then(response);
export const sendChatMessage = (message, payload = {}) =>
  unwrap(API.post('/chat', { message, ...payload })).then(response);

export default API;
