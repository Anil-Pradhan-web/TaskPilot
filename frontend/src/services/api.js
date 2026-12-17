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

export const getApiErrorMessage = (err) => {
  const payload = err?.response?.data;
  
  if (payload?.message) {
    return payload.message;
  }

  if (payload?.detail) {
    return Array.isArray(payload.detail)
      ? payload.detail.map((item) => item.msg || item.message || String(item)).join(', ')
      : String(payload.detail);
  }

  if (err?.code === 'ECONNABORTED') return 'Backend request timed out. Please try again.';
  if (err?.message === 'Network Error') {
    return 'Cannot reach backend API. Please check that the backend server is running.';
  }
  if (err?.response?.status === 401) return 'API authentication failed. Check your API key.';
  if (err?.response?.status === 404) return 'Requested resource not found on server.';
  if (err?.response?.status === 429) return 'Rate limit reached. Please wait a moment and try again.';
  if (err?.response?.status === 500) {
    return 'Backend server error. Check server logs for details.';
  }
  
  return err?.message || 'Unexpected API error occurred.';
};

const unwrap = (promise) =>
  promise.then((res) => {
    const body = res.data;
    if (body?.success === false) {
      const errorMsg = body?.message || body?.data?.error || 'Backend request failed.';
      throw new Error(errorMsg);
    }
    return body?.data ?? body;
  });
const response = (data) => ({ data });

export const runPipeline = () =>
  unwrap(API.post('/orchestrate/run')).then((data) => {
    if (data?.status === 'failed') {
      throw new Error(data.error || `Pipeline failed at ${data.failed_agent || 'unknown stage'}.`);
    }
    return response(data);
  });
export const getLatestPipelineRun = () => unwrap(API.get('/orchestrate/latest')).then(response);
export const getQualityReports = () => unwrap(API.get('/quality/reports')).then(response);
export const getRankedTasks = () => unwrap(API.get('/tasks/ranked')).then(response);
export const generatePlan = (data) => unwrap(API.post('/daily-plan', data)).then(response);
export const getPlan = (date) => unwrap(API.get(`/daily-plan/${date}`)).then(response);
export const getTasks = () =>
  unwrap(API.get('/tasks')).then((data) => response(Array.isArray(data) ? data : data?.tasks || []));
export const getTaskDetail = (id) =>
  unwrap(API.get(`/tasks/${id}`)).then((data) =>
    response(data?.task ? { ...data.task, quality: data.quality, priority: data.priority, context_links: data.context_links } : data)
  );
export const getPlansList = () => unwrap(API.get('/daily-plans')).then(response);
export const updateTaskStatus = (id, status) => unwrap(API.post(`/tasks/${id}/status`, { status })).then(response);
export const getHealthStatus = () => API.get('/health').then((res) => ({ data: res.data }));
export const sendChatMessage = (message, payload = {}) =>
  unwrap(API.post('/chat', { message, ...payload })).then(response);

export default API;
