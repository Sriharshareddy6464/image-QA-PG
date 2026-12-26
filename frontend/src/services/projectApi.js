const API_BASE = import.meta.env.VITE_API_BASE ?? "";

const BACKEND_DOWN_MESSAGE = "Cannot reach the IMG QA backend. Try again.";
const BACKEND_DOWN_STATUSES = new Set([500, 502, 503, 504]);

async function request(path, options) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch {
    throw new Error(BACKEND_DOWN_MESSAGE);
  }
  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const hasDetail = typeof detail === "string" && detail.trim().length > 0;
    const error = new Error(
      hasDetail
        ? detail
        : BACKEND_DOWN_STATUSES.has(response.status)
          ? BACKEND_DOWN_MESSAGE
          : `Request failed with status ${response.status}.`,
    );
    error.status = response.status;
    throw error;
  }
  return data;
}

export async function createProject() {
  return request("/api/projects", { method: "POST" });
}

export async function getProject(projectId) {
  return request(`/api/projects/${projectId}`);
}

export async function listProjects({ limit = 50, offset = 0 } = {}) {
  return request(`/api/projects?limit=${limit}&offset=${offset}`);
}

export async function deleteProject(projectId) {
  return request(`/api/projects/${projectId}`, { method: "DELETE" });
}

export async function uploadProjectFile(projectId, category, file, replaces) {
  const form = new FormData();
  form.append("category", category);
  form.append("file", file);
  if (replaces) form.append("replaces", replaces);
  return request(`/api/projects/${projectId}/files`, { method: "POST", body: form });
}

export async function removeProjectFile(projectId, fileId) {
  return request(`/api/projects/${projectId}/files/${fileId}`, { method: "DELETE" });
}

export async function sendProjectMessage(projectId, message) {
  return request(`/api/projects/${projectId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });
}

export function projectFileUrl(projectId, fileId) {
  return `${API_BASE}/api/projects/${projectId}/files/${fileId}`;
}
