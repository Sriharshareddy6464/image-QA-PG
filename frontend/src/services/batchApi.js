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

function jsonBody(value) {
  return {
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  };
}

export async function createBatch() {
  return request("/api/batches", { method: "POST" });
}

export async function getBatch(batchId) {
  return request(`/api/batches/${batchId}`);
}

export async function listBatches({ limit = 50, offset = 0 } = {}) {
  return request(`/api/batches?limit=${limit}&offset=${offset}`);
}

export async function deleteBatch(batchId) {
  return request(`/api/batches/${batchId}`, { method: "DELETE" });
}

export async function uploadBatchAsset(batchId, { category, kind, file, replaces, active = true }) {
  const form = new FormData();
  form.append("category", category);
  form.append("kind", kind);
  form.append("file", file);
  if (replaces) form.append("replaces", replaces);
  form.append("active", String(active));
  return request(`/api/batches/${batchId}/assets`, { method: "POST", body: form });
}

export async function removeBatchAsset(batchId, assetId) {
  return request(`/api/batches/${batchId}/assets/${assetId}`, { method: "DELETE" });
}

export async function activateBatchAsset(batchId, assetId) {
  return request(`/api/batches/${batchId}/assets/${assetId}/activate`, { method: "POST" });
}

export function batchAssetUrl(batchId, assetId) {
  return `${API_BASE}/api/batches/${batchId}/assets/${assetId}`;
}

export async function processBatch(batchId) {
  return request(`/api/batches/${batchId}/process`, { method: "POST" });
}

export async function listJobs(batchId) {
  return request(`/api/batches/${batchId}/processing?limit=100`);
}

export async function retryJob(batchId, jobId) {
  return request(`/api/batches/${batchId}/processing/${jobId}/retry`, { method: "POST" });
}

export async function getAssetDetections(batchId, assetId, runId) {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
  return request(`/api/batches/${batchId}/assets/${assetId}/detections${query}`);
}

export async function listAssetDetectionRuns(batchId, assetId, { limit = 50, offset = 0 } = {}) {
  return request(
    `/api/batches/${batchId}/assets/${assetId}/detection-runs?limit=${limit}&offset=${offset}`,
  );
}

export async function getAssetDetectionRun(batchId, assetId, runId) {
  return request(
    `/api/batches/${batchId}/assets/${assetId}/detection-runs/${encodeURIComponent(runId)}`,
  );
}

export async function listScenes(batchId) {
  return request(`/api/batches/${batchId}/scenes`);
}

export async function getScene(batchId, sceneRef) {
  return request(`/api/batches/${batchId}/scenes/${encodeURIComponent(sceneRef)}`);
}

export async function getIntelligence(batchId) {
  return request(`/api/batches/${batchId}/intelligence`);
}

export async function generatePrompts(batchId, sceneRef, text = "") {
  return request(`/api/batches/${batchId}/scenes/${encodeURIComponent(sceneRef)}/prompts`, {
    method: "POST",
    ...jsonBody({ request: text }),
  });
}

export async function listPrompts(batchId, limit = 20) {
  return request(`/api/batches/${batchId}/prompts?limit=${limit}`);
}

export async function getHistory(batchId) {
  return request(`/api/batches/${batchId}/history`);
}

export async function sendBatchMessage(batchId, message) {
  return request(`/api/batches/${batchId}/messages`, {
    method: "POST",
    ...jsonBody({ message }),
  });
}
