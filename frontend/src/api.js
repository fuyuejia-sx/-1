const API_BASE = '/api';
const STORAGE_KEY = 'nebula_agent_rbac_user_id';

let activeUserId =
  (typeof window !== 'undefined' && window.localStorage.getItem(STORAGE_KEY)) ||
  'user_admin';

export function getActiveUserId() {
  return activeUserId;
}

export function setActiveUserId(userId) {
  activeUserId = userId;
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, userId);
  }
}

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-User-Id': activeUserId,
      ...(options.headers || {}),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `请求失败 (${res.status})`);
  }
  return data;
}

export const api = {
  health: () => request('/health'),
  listAuthUsers: () => request('/auth/users'),
  listAuditLogs: (limit = 30) => request(`/audit/logs?limit=${limit}`),

  listSessions: () => request('/sessions'),
  createSession: (title = '新对话') =>
    request('/sessions', { method: 'POST', body: JSON.stringify({ title }) }),
  getSessionMessages: (sessionId) => request(`/sessions/${sessionId}/messages`),
  deleteSession: (sessionId) =>
    request(`/sessions/${sessionId}`, { method: 'DELETE' }),

  listKbDocs: () => request('/kb/docs'),
  readKbDoc: (filename) => request(`/kb/docs/${encodeURIComponent(filename)}`),
  saveKbDoc: (filename, content, reindex = true) =>
    request('/kb/docs', {
      method: 'POST',
      body: JSON.stringify({ filename, content, reindex }),
    }),
  deleteKbDoc: (filename) =>
    request(`/kb/docs/${encodeURIComponent(filename)}`, { method: 'DELETE' }),
  reindexKb: () => request('/kb/reindex', { method: 'POST' }),

  listOrders: () => request('/orders'),
  listTickets: () => request('/tickets'),
  updateTicketStatus: (ticketId, status) =>
    request(`/tickets/${encodeURIComponent(ticketId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    }),
  listEmails: () => request('/emails'),
};

export async function streamChat({ sessionId, message, onEvent, signal }) {
  const res = await fetch(`${API_BASE}/chat/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-User-Id': activeUserId,
    },
    body: JSON.stringify({
      session_id: sessionId,
      message,
      user_id: activeUserId,
    }),
    signal,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || `流式请求失败 (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const parts = buffer.split('\n\n');
    buffer = parts.pop() || '';

    for (const part of parts) {
      const line = part
        .split('\n')
        .find((l) => l.startsWith('data: '));
      if (!line) continue;
      const jsonStr = line.slice(6).trim();
      if (!jsonStr) continue;
      try {
        const parsed = JSON.parse(jsonStr);
        onEvent(parsed);
      } catch (e) {
        console.warn('SSE parse warning:', e);
      }
    }
  }
}
