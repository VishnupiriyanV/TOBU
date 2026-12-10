import axios from 'axios';

// Absolute on purpose: the packaged app loads from file://, where relative URLs break.
export const API_BASE = 'http://127.0.0.1:8000/api/v1';

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
});

// Any request that can't reach the backend tells the app at once,
// so the status bar doesn't wait for its next poll.
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (!err.response) window.dispatchEvent(new Event('tobu:connection-lost'));
    return Promise.reject(err);
  },
);

// ── Unwrap envelope: { ok, data } → data ──
const unwrap = (res) => res.data.data;

// ── Search ──
export const searchHybrid = (payload) =>
  api.post('/search/hybrid', payload).then(unwrap);

export const searchSemantic = (query, limit = 20) =>
  api.post(`/search/semantic?query=${encodeURIComponent(query)}&limit=${limit}`).then(unwrap);

export const searchKeyword = (query) =>
  api.post(`/search/keyword?query=${encodeURIComponent(query)}`).then(unwrap);

// ── Jobs ──
export const getJobs = (status = null, limit = 100) => {
  const params = new URLSearchParams();
  if (status) params.set('status', status);
  params.set('limit', limit);
  return api.get(`/jobs/?${params}`).then(unwrap);
};

export const getJob = (id) =>
  api.get(`/jobs/${id}`).then(unwrap);

export const retryJob = (id) =>
  api.post(`/jobs/${id}/retry`).then(unwrap);

export const cancelJob = (id) =>
  api.post(`/jobs/${id}/cancel`).then(unwrap);

// ── Ingest ──
export const ingestFile = (filePath, sourceType = 'video', maxRetries = 3) =>
  api.post('/ingest/file', { file_path: filePath, source_type: sourceType, max_retries: maxRetries }).then(unwrap);

export const ingestFolder = (folderPath, recursive = true) =>
  api.post('/ingest/folder', { folder_path: folderPath, recursive }).then(unwrap);

export const reindexFile = (filePath) =>
  api.post('/ingest/reindex', { file_path: filePath }).then(unwrap);

export const deleteFile = (filePath) =>
  api.delete(`/ingest/file?file_path=${encodeURIComponent(filePath)}`).then(unwrap);

// ── Media ──
export const getMediaDetail = (id) =>
  api.get(`/media/${id}`).then(unwrap);

export const getMediaSegments = (id, limit = 200) =>
  api.get(`/media/${id}/segments?limit=${limit}`).then(unwrap);

export const getMediaServeUrl = (filePath) => 
  `${API_BASE}/media/serve?file_path=${encodeURIComponent(filePath)}`;

export const openMediaNative = (filePath) =>
  api.post('/media/open', { file_path: filePath }).then(unwrap);

// ── Library ──
export const getLibrary = () =>
  api.get('/library').then(unwrap);

// Removes a folder's files from the index. Files on disk are never touched.
export const removeFolder = (folderPath) =>
  api.delete('/system/workspace-folder', { data: { folder_path: folderPath } }).then((res) => res.data);

// ── Onboarding ──
export const setOnboardingCompleted = () =>
  api.post('/system/onboarding-completed', { completed: true }).then(unwrap);

// ── System ──
export const getHealth = () =>
  api.get('/health').then(unwrap);

export const getSystemStatus = () =>
  api.get('/system/status').then(unwrap);

export const getIntegrity = () =>
  api.get('/system/integrity').then(unwrap);

export const createBackup = (label = null) => {
  const params = label ? `?label=${encodeURIComponent(label)}` : '';
  return api.post(`/system/backup${params}`).then(unwrap);
};

export const browseFile = () =>
  api.get('/system/browse-file').then(unwrap);

export const browseFolder = () =>
  api.get('/system/browse-folder').then(unwrap);

// Native pickers when running in the desktop app, else the backend's dialog.
export async function pickFolder() {
  if (window.electron?.pickFolder) return (await window.electron.pickFolder()) || '';
  return (await browseFolder()).path || '';
}

export async function pickFiles() {
  if (window.electron?.pickFiles) return (await window.electron.pickFiles()) || [];
  const { path } = await browseFile();
  return path ? [path] : [];
}

// ── Models and settings ──
export const getModelStatus = () =>
  api.get('/system/models/status').then(unwrap);

export const downloadModels = () =>
  api.post('/system/models/download').then(unwrap);

export const getSettings = () =>
  api.get('/system/settings').then(unwrap);

export const saveSettings = (settings) =>
  api.post('/system/settings', settings).then(unwrap);

// ── Lectures from links, sample course ──
export const ingestUrl = (url, folderPath) =>
  api.post('/ingest/url', { url, folder_path: folderPath }).then(unwrap);

export const installSample = () =>
  api.post('/sample/install').then(unwrap);

export const getSampleStatus = () =>
  api.get('/sample/status').then(unwrap);

// ── Lecture detail ──
export const getTranscript = (filePath) =>
  api.get(`/media/transcript?file_path=${encodeURIComponent(filePath)}`).then(unwrap);

export const getLinks = (filePath) =>
  api.get(`/media/links?file_path=${encodeURIComponent(filePath)}`).then(unwrap);

export const captionsUrl = (filePath, format = 'srt') =>
  `${API_BASE}/media/captions?file_path=${encodeURIComponent(filePath)}&format=${format}`;

export const searchTimeline = (payload) =>
  api.post('/search/timeline', payload).then(unwrap);

export const searchImage = (file) => {
  const form = new FormData();
  form.append('image', file);
  return api.post('/search/image', form, { headers: { 'Content-Type': 'multipart/form-data' } }).then(unwrap);
};

export const uploadRecording = (blob, folderPath, name) => {
  const form = new FormData();
  form.append('audio', blob, name);
  form.append('folder_path', folderPath);
  return api.post('/ingest/recording', form, { headers: { 'Content-Type': 'multipart/form-data' } }).then(unwrap);
};


export default api;
