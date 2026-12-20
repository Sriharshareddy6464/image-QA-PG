const API_BASE = import.meta.env.VITE_API_BASE ?? "";
export const SESSION_STORAGE_KEY = "imgqa.session_id";

async function request(path, options) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch {
    throw new Error(
      "Cannot reach the IMG QA API. Make sure the backend is running on port 8000.",
    );
  }
  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const error = new Error(
      typeof detail === "string" ? detail : `Request failed with status ${response.status}.`,
    );
    error.status = response.status;
    throw error;
  }
  return data;
}

function jsonBody(value) {
  return {
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  };
}

export async function createSession() {
  return request("/api/sessions", { method: "POST" });
}

export async function getSession(sessionId) {
  return request(`/api/sessions/${sessionId}`);
}

export async function listSessions({ limit = 50, offset = 0 } = {}) {
  return request(`/api/sessions?limit=${limit}&offset=${offset}`);
}

export async function updatePrompt(sessionId, originalPrompt) {
  return request(`/api/sessions/${sessionId}`, {
    method: "PATCH",
    ...jsonBody({ original_prompt: originalPrompt }),
  });
}

export async function deleteSession(sessionId) {
  return request(`/api/sessions/${sessionId}`, { method: "DELETE" });
}

export async function uploadImage(sessionId, role, file, replaces) {
  const form = new FormData();
  form.append("role", role);
  form.append("file", file);
  if (replaces) form.append("replaces", replaces);
  return request(`/api/sessions/${sessionId}/images`, { method: "POST", body: form });
}

export async function removeImage(sessionId, assetId) {
  return request(`/api/sessions/${sessionId}/images/${assetId}`, { method: "DELETE" });
}

export async function analyzeImage(sessionId, assetId) {
  return request(`/api/sessions/${sessionId}/images/${assetId}/analyze`, {
    method: "POST",
  });
}

export async function getAnalysis(sessionId, assetId) {
  return request(`/api/sessions/${sessionId}/images/${assetId}/analysis`);
}

export async function listAnalyses(sessionId) {
  return request(`/api/sessions/${sessionId}/analyses`);
}

export async function getImageDetections(sessionId, assetId, runId) {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
  return request(`/api/sessions/${sessionId}/images/${assetId}/detections${query}`);
}

export async function listImageDetectionRuns(sessionId, assetId, { limit = 50, offset = 0 } = {}) {
  return request(
    `/api/sessions/${sessionId}/images/${assetId}/detection-runs?limit=${limit}&offset=${offset}`,
  );
}

export async function getImageDetectionRun(sessionId, assetId, runId) {
  return request(
    `/api/sessions/${sessionId}/images/${assetId}/detection-runs/${encodeURIComponent(runId)}`,
  );
}

export async function sendMessage(sessionId, message, assetIds = []) {
  return request(`/api/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, asset_ids: assetIds }),
  });
}

export function imageUrl(sessionId, assetId) {
  return `${API_BASE}/api/sessions/${sessionId}/images/${assetId}`;
}

export async function ensureSession() {
  const stored = window.localStorage.getItem(SESSION_STORAGE_KEY);
  if (stored) {
    try {
      return await getSession(stored);
    } catch {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
    }
  }
  const session = await createSession();
  window.localStorage.setItem(SESSION_STORAGE_KEY, session.session_id);
  return session;
}
