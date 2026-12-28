import {
  validateImageFile,
  validateSheetFile,
} from "../features/query/fileValidation";

const API_BASE = import.meta.env.VITE_API_BASE ?? "";
const PREFIX = "/api/query-sessions";
export const UPLOAD_GROUP_SIZE = 4;

function resolveUrl(url) {
  if (!url) return "";
  if (/^https?:\/\//i.test(url)) return url;
  return `${API_BASE}${url}`;
}

function normalizeFile(raw) {
  if (!raw) return null;
  return {
    id: raw.id,
    name: raw.name,
    kind: raw.kind,
    size: raw.size_bytes,
    mimeType: raw.mime_type || "",
    createdAt: raw.created_at,
    url: resolveUrl(raw.url),
  };
}

function normalizeSession(raw) {
  if (!raw) return null;
  return {
    id: raw.id,
    title: raw.title,
    createdAt: raw.created_at,
    updatedAt: raw.updated_at,
    masterShots: Array.isArray(raw.master_shots)
      ? raw.master_shots.map(normalizeFile)
      : [],
    shotSheet: raw.shot_sheet ? normalizeFile(raw.shot_sheet) : null,
    masterSheet: raw.master_sheet ? normalizeFile(raw.master_sheet) : null,
    shots: Array.isArray(raw.shots) ? raw.shots.map(normalizeFile) : [],
  };
}

function normalizeSessionSummary(raw) {
  return {
    id: raw.id,
    title: raw.title,
    createdAt: raw.created_at,
    updatedAt: raw.updated_at,
    masterCount: raw.master_count ?? 0,
    shotCount: raw.shot_count ?? 0,
  };
}

const BACKEND_DOWN_MESSAGE = "Cannot reach the IMG QA backend. Try again.";
const BACKEND_DOWN_STATUSES = new Set([500, 502, 503, 504]);

async function request(path, options) {
  let response;
  try {
    response = await fetch(`${API_BASE}${PREFIX}${path}`, options);
  } catch {
    throw new Error(BACKEND_DOWN_MESSAGE);
  }

  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const hasDetail = typeof detail === "string" && detail.trim().length > 0;
    const message = hasDetail
      ? detail
      : BACKEND_DOWN_STATUSES.has(response.status)
        ? BACKEND_DOWN_MESSAGE
        : `Request failed with status ${response.status}.`;
    const error = new Error(message);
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

export function fileUrl(sessionId, fileId) {
  return `${API_BASE}${PREFIX}/${encodeURIComponent(sessionId)}/files/${encodeURIComponent(fileId)}`;
}

export async function listSessions({ limit = 50, offset = 0 } = {}) {
  const data = await request(`?limit=${limit}&offset=${offset}`);
  const items = Array.isArray(data?.items)
    ? data.items.map(normalizeSessionSummary)
    : [];
  return {
    items,
    total: typeof data?.total === "number" ? data.total : items.length,
  };
}

export async function getSession(sessionId) {
  const data = await request(`/${encodeURIComponent(sessionId)}`);
  return normalizeSession(data);
}

export async function createSession({ title } = {}) {
  const body =
    typeof title === "string" && title.trim() ? { title: title.trim() } : {};
  const data = await request("", {
    method: "POST",
    ...jsonBody(body),
  });
  return normalizeSession(data);
}

export async function renameSession(sessionId, newTitle) {
  const trimmed = typeof newTitle === "string" ? newTitle.trim() : "";
  if (!trimmed) {
    const error = new Error("Title cannot be empty.");
    error.status = 422;
    throw error;
  }
  const data = await request(`/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    ...jsonBody({ title: trimmed }),
  });
  return normalizeSession(data);
}

export async function deleteSession(sessionId) {
  return request(`/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
}

function chunkFiles(files, size) {
  const groups = [];
  for (let i = 0; i < files.length; i += size) {
    groups.push(files.slice(i, i + size));
  }
  return groups;
}

async function uploadImageGroups(sessionId, files, endpoint, { onGroupDone } = {}) {
  const list = Array.from(files || []);
  const validFiles = [];
  const rejected = [];

  for (const file of list) {
    const check = validateImageFile(file);
    if (!check.valid) {
      rejected.push({ name: file?.name || "file", reason: check.reason });
    } else {
      validFiles.push(file);
    }
  }

  const groups = chunkFiles(validFiles, UPLOAD_GROUP_SIZE);
  const added = [];
  const failedFiles = [];
  let latestSession = null;
  let lastError = "";
  let processed = 0;

  for (const group of groups) {
    const form = new FormData();
    for (const file of group) {
      form.append("files", file);
    }

    try {
      const data = await request(`/${encodeURIComponent(sessionId)}/${endpoint}`, {
        method: "POST",
        body: form,
      });
      const session = normalizeSession(data?.session);
      const groupAdded = Array.isArray(data?.added)
        ? data.added.map(normalizeFile)
        : [];
      const groupRejected = Array.isArray(data?.rejected) ? data.rejected : [];

      latestSession = session;
      added.push(...groupAdded);
      rejected.push(...groupRejected);
      processed += group.length;

      if (onGroupDone) {
        onGroupDone({
          session,
          added: groupAdded,
          rejected: groupRejected,
          failed: [],
          processed,
          total: validFiles.length,
          error: "",
        });
      }
    } catch (err) {
      const message = err?.message || "Upload failed.";
      lastError = message;
      failedFiles.push(...group);
      processed += group.length;

      if (onGroupDone) {
        onGroupDone({
          session: latestSession,
          added: [],
          rejected: [],
          failed: group,
          processed,
          total: validFiles.length,
          error: message,
        });
      }
    }
  }

  return {
    session: latestSession,
    added,
    rejected,
    failedFiles,
    error: lastError,
    totalValid: validFiles.length,
  };
}

export async function addMasterShots(sessionId, files, options) {
  return uploadImageGroups(sessionId, files, "master-shots", options);
}

export async function addShots(sessionId, files, options) {
  return uploadImageGroups(sessionId, files, "shots", options);
}

export async function setShotSheet(sessionId, fileOrList) {
  const list =
    fileOrList == null
      ? []
      : typeof fileOrList.length === "number" && typeof fileOrList !== "string"
        ? Array.from(fileOrList)
        : [fileOrList];

  if (list.length === 0) {
    return { session: null, sheet: null, rejected: [] };
  }

  if (list.length > 1) {
    return {
      session: null,
      sheet: null,
      rejected: [
        {
          name: list.map((item) => item?.name || "file").join(", "),
          reason: "Choose only one shot division sheet.",
        },
      ],
    };
  }

  const file = list[0];
  const check = validateSheetFile(file);
  if (!check.valid) {
    return {
      session: null,
      sheet: null,
      rejected: [{ name: file?.name || "file", reason: check.reason }],
    };
  }

  const form = new FormData();
  form.append("file", file);

  const data = await request(`/${encodeURIComponent(sessionId)}/shot-sheet`, {
    method: "PUT",
    body: form,
  });
  const session = normalizeSession(data);
  return {
    session,
    sheet: session?.shotSheet ?? null,
    rejected: [],
  };
}

export async function uploadSheets(sessionId, files) {
  const list = Array.from(files || []);
  const validFiles = [];
  const rejected = [];

  for (const file of list) {
    const check = validateSheetFile(file);
    if (!check.valid) {
      rejected.push({ name: file?.name || "file", reason: check.reason });
    } else {
      validFiles.push(file);
    }
  }

  if (validFiles.length === 0) {
    return { session: null, added: [], rejected };
  }

  const form = new FormData();
  for (const file of validFiles) {
    form.append("files", file);
  }

  const data = await request(`/${encodeURIComponent(sessionId)}/sheets`, {
    method: "POST",
    body: form,
  });
  const session = normalizeSession(data?.session);
  const added = Array.isArray(data?.added)
    ? data.added.map((item) => ({
        file: normalizeFile(item.file),
        type: item.type,
      }))
    : [];
  const serverRejected = Array.isArray(data?.rejected) ? data.rejected : [];
  return {
    session,
    added,
    rejected: [...rejected, ...serverRejected],
  };
}

export async function getPlan(sessionId) {
  return request(`/${encodeURIComponent(sessionId)}/plan`);
}

export async function linkPlanScene(sessionId, scene, masterId) {
  return request(
    `/${encodeURIComponent(sessionId)}/plan/scenes/${encodeURIComponent(scene)}`,
    {
      method: "PATCH",
      ...jsonBody({ master_id: masterId || null }),
    },
  );
}

export async function linkPlanShot(sessionId, number, fileId) {
  return request(
    `/${encodeURIComponent(sessionId)}/plan/shots/${encodeURIComponent(number)}`,
    {
      method: "PATCH",
      ...jsonBody({ file_id: fileId || null }),
    },
  );
}

export async function removeFile(sessionId, fileId) {
  const data = await request(
    `/${encodeURIComponent(sessionId)}/files/${encodeURIComponent(fileId)}`,
    { method: "DELETE" },
  );
  return {
    session: normalizeSession(data),
  };
}

export async function startRun(sessionId, { note } = {}) {
  const body =
    typeof note === "string" && note.trim().length > 0
      ? { note: note.trim() }
      : {};
  return request(`/${encodeURIComponent(sessionId)}/runs`, {
    method: "POST",
    ...jsonBody(body),
  });
}

export async function getLatestRun(sessionId) {
  return request(`/${encodeURIComponent(sessionId)}/runs/latest`);
}

export async function updateRunResult(sessionId, fileId, patch) {
  return request(
    `/${encodeURIComponent(sessionId)}/runs/latest/results/${encodeURIComponent(fileId)}`,
    {
      method: "PATCH",
      ...jsonBody(patch),
    },
  );
}

function normalizeTake(raw) {
  if (!raw) return null;
  return {
    ...raw,
    url: resolveUrl(raw.url),
    check_status: raw.check_status || "none",
    detections: Array.isArray(raw.detections) ? raw.detections : [],
  };
}

function normalizePrompt(raw) {
  if (!raw) return null;
  return {
    ...raw,
    file_ids: Array.isArray(raw.file_ids) ? raw.file_ids : [],
    versions: Array.isArray(raw.versions) ? raw.versions : [],
    takes: Array.isArray(raw.takes) ? raw.takes.map(normalizeTake) : [],
  };
}

export async function listRedoPrompts(sessionId) {
  const data = await request(`/${encodeURIComponent(sessionId)}/redo-prompts`);
  const items = Array.isArray(data?.items)
    ? data.items.map(normalizePrompt)
    : [];
  return { items };
}

export async function createRedoPrompts(sessionId, { mode, fileIds, instruction }) {
  const data = await request(`/${encodeURIComponent(sessionId)}/redo-prompts`, {
    method: "POST",
    ...jsonBody({
      mode,
      file_ids: fileIds,
      instruction: typeof instruction === "string" ? instruction.trim() : "",
    }),
  });
  const items = Array.isArray(data?.items)
    ? data.items.map(normalizePrompt)
    : [];
  return { items };
}

export async function updateRedoPrompt(sessionId, promptId, text) {
  const data = await request(
    `/${encodeURIComponent(sessionId)}/redo-prompts/${encodeURIComponent(promptId)}`,
    {
      method: "PATCH",
      ...jsonBody({ text }),
    },
  );
  return normalizePrompt(data);
}

export async function deleteRedoPrompt(sessionId, promptId) {
  return request(
    `/${encodeURIComponent(sessionId)}/redo-prompts/${encodeURIComponent(promptId)}`,
    { method: "DELETE" },
  );
}

export async function addRedoPromptTakes(sessionId, promptId, files, { onGroupDone } = {}) {
  const list = Array.from(files || []);
  const validFiles = [];
  const rejected = [];

  for (const file of list) {
    const check = validateImageFile(file);
    if (!check.valid) {
      rejected.push({ name: file?.name || "file", reason: check.reason });
    } else {
      validFiles.push(file);
    }
  }

  const groups = chunkFiles(validFiles, UPLOAD_GROUP_SIZE);
  const added = [];
  const failedFiles = [];
  let latestPrompt = null;
  let lastError = "";
  let processed = 0;

  for (const group of groups) {
    const form = new FormData();
    for (const file of group) {
      form.append("files", file);
    }

    try {
      const data = await request(
        `/${encodeURIComponent(sessionId)}/redo-prompts/${encodeURIComponent(promptId)}/takes`,
        {
          method: "POST",
          body: form,
        },
      );
      const prompt = normalizePrompt(data?.prompt);
      const groupAdded = Array.isArray(data?.added)
        ? data.added.map(normalizeTake)
        : [];
      const groupRejected = Array.isArray(data?.rejected) ? data.rejected : [];

      latestPrompt = prompt;
      added.push(...groupAdded);
      rejected.push(...groupRejected);
      processed += group.length;

      if (onGroupDone) {
        onGroupDone({
          prompt,
          added: groupAdded,
          rejected: groupRejected,
          failed: [],
          processed,
          total: validFiles.length,
          error: "",
        });
      }
    } catch (err) {
      const message = err?.message || "Upload failed.";
      lastError = message;
      failedFiles.push(...group);
      processed += group.length;

      if (onGroupDone) {
        onGroupDone({
          prompt: latestPrompt,
          added: [],
          rejected: [],
          failed: group,
          processed,
          total: validFiles.length,
          error: message,
        });
      }
    }
  }

  return {
    prompt: latestPrompt,
    added,
    rejected,
    failedFiles,
    error: lastError,
    totalValid: validFiles.length,
  };
}

export async function recheckRedoPrompt(sessionId, promptId) {
  const data = await request(
    `/${encodeURIComponent(sessionId)}/redo-prompts/${encodeURIComponent(promptId)}/recheck`,
    { method: "POST" },
  );
  return normalizePrompt(data);
}

export async function updateRedoTake(sessionId, promptId, takeId, patch) {
  const data = await request(
    `/${encodeURIComponent(sessionId)}/redo-prompts/${encodeURIComponent(promptId)}/takes/${encodeURIComponent(takeId)}`,
    {
      method: "PATCH",
      ...jsonBody(patch),
    },
  );
  return normalizePrompt(data);
}

export async function createNextPromptVersion(sessionId, promptId, { instruction } = {}) {
  const body =
    typeof instruction === "string" && instruction.trim().length > 0
      ? { instruction: instruction.trim() }
      : {};
  const data = await request(
    `/${encodeURIComponent(sessionId)}/redo-prompts/${encodeURIComponent(promptId)}/next`,
    {
      method: "POST",
      ...jsonBody(body),
    },
  );
  return normalizePrompt(data);
}
