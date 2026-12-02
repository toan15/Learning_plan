const API_BASE = '/api/v1';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (res.status === 204) {
    return null;
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = data?.detail || `Lỗi máy chủ (${res.status})`;
    throw new Error(detail);
  }
  return data;
}

export const api = {
  health() {
    return request('/health');
  },
  listDocuments() {
    return request('/documents');
  },
  getDocument(docId) {
    return request(`/documents/${encodeURIComponent(docId)}`);
  },
  getSegments(docId) {
    return request(`/documents/${encodeURIComponent(docId)}/segments`);
  },
  uploadDocument(file) {
    const formData = new FormData();
    formData.append('file', file);
    return request('/documents', { method: 'POST', body: formData });
  },
  deleteDocument(docId) {
    return request(`/documents/${encodeURIComponent(docId)}`, { method: 'DELETE' });
  },
  getCourse(docId) {
    return request(`/documents/${encodeURIComponent(docId)}/course`);
  },
  getLesson(lessonId) {
    return request(`/lessons/${encodeURIComponent(lessonId)}`);
  },
  generateLesson(lessonId, payload = {}) {
    return request(`/lessons/${encodeURIComponent(lessonId)}/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },
  updateLessonProgress(lessonId, isCompleted) {
    return request(`/lessons/${encodeURIComponent(lessonId)}/progress`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ is_completed: Boolean(isCompleted) }),
    });
  },
  askLessonQuestion(lessonId, question) {
    return request(`/lessons/${encodeURIComponent(lessonId)}/qa`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    });
  },
  getSettings() {
    return request('/settings');
  },
  updateSettings(payload) {
    return request('/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },
  testGemini(payload = {}) {
    return request('/settings/test-gemini', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },
};
