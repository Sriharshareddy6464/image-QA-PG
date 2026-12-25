import { validateImageFile, validateSheetFile } from "../features/query/fileValidation";

export const IS_SAMPLE_DATA = true;

let nextCounter = 1;
const listeners = new Set();

function makeId(prefix) {
  const value = `${prefix}-${Date.now().toString(36)}-${nextCounter}`;
  nextCounter += 1;
  return value;
}

function nowIso() {
  return new Date().toISOString();
}

function cloneFile(file) {
  return file ? { ...file } : null;
}

function cloneSession(session) {
  return {
    ...session,
    masterShots: session.masterShots.map(cloneFile),
    shotSheet: cloneFile(session.shotSheet),
    shots: session.shots.map(cloneFile),
  };
}

function revokeObjectUrl(file) {
  if (file?.url && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    try {
      URL.revokeObjectURL(file.url);
    } catch {
      // Ignore already-revoked or invalid URLs
    }
  }
}

function createPreviewUrl(file) {
  if (typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
    return URL.createObjectURL(file);
  }
  return "";
}

function notify() {
  listeners.forEach((listener) => listener());
}

function minutesAgoIso(minutes) {
  return new Date(Date.now() - minutes * 60 * 1000).toISOString();
}

// Initial in-memory sample sessions (fewer than 8 so remaining dashboard blocks stay empty and quiet).
const sessions = new Map([
  [
    "q-sample-1",
    {
      id: "q-sample-1",
      type: "query",
      title: "Rooftop chase continuity",
      createdAt: minutesAgoIso(180),
      updatedAt: minutesAgoIso(45),
      masterShots: [],
      shotSheet: null,
      shots: [],
    },
  ],
  [
    "b-sample-1",
    {
      id: "b-sample-1",
      type: "batch",
      title: "Harbor night sequence",
      createdAt: minutesAgoIso(1500),
      updatedAt: minutesAgoIso(320),
      masterShots: [],
      shotSheet: null,
      shots: [],
    },
  ],
  [
    "p-sample-1",
    {
      id: "p-sample-1",
      type: "project",
      title: "Winter harbour film",
      createdAt: minutesAgoIso(4200),
      updatedAt: minutesAgoIso(1600),
      masterShots: [],
      shotSheet: null,
      shots: [],
    },
  ],
]);

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function listSessions() {
  return Array.from(sessions.values())
    .sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt))
    .map(cloneSession);
}

export function getSession(sessionId) {
  const session = sessions.get(sessionId);
  return session ? cloneSession(session) : null;
}

export function createSession({ type = "query", title } = {}) {
  const id = makeId(type === "batch" ? "b" : type === "project" ? "p" : "q");
  const defaultTitle =
    type === "batch"
      ? "Untitled batch session"
      : type === "project"
        ? "Untitled project session"
        : "Untitled query session";
  const timestamp = nowIso();
  const session = {
    id,
    type,
    title: typeof title === "string" && title.trim() ? title.trim() : defaultTitle,
    createdAt: timestamp,
    updatedAt: timestamp,
    masterShots: [],
    shotSheet: null,
    shots: [],
  };
  sessions.set(id, session);
  notify();
  return cloneSession(session);
}

export function renameSession(sessionId, newTitle) {
  const session = sessions.get(sessionId);
  if (!session) {
    throw new Error("Session not found.");
  }
  const trimmed = typeof newTitle === "string" ? newTitle.trim() : "";
  if (!trimmed) {
    throw new Error("Title cannot be empty.");
  }
  session.title = trimmed;
  session.updatedAt = nowIso();
  notify();
  return cloneSession(session);
}

function appendImageFiles(sessionId, files, targetKey) {
  const session = sessions.get(sessionId);
  if (!session) {
    throw new Error("Session not found.");
  }
  const list = Array.from(files || []);
  const added = [];
  const rejected = [];

  for (const file of list) {
    const check = validateImageFile(file);
    if (!check.valid) {
      rejected.push({ name: file?.name || "file", reason: check.reason });
      continue;
    }
    const entry = {
      id: makeId(targetKey === "masterShots" ? "m" : "s"),
      name: file.name,
      size: file.size,
      type: file.type || "",
      url: createPreviewUrl(file),
      addedAt: nowIso(),
    };
    session[targetKey].push(entry);
    added.push(cloneFile(entry));
  }

  if (added.length > 0) {
    session.updatedAt = nowIso();
    notify();
  }

  return {
    session: cloneSession(session),
    added,
    rejected,
  };
}

export function addMasterShots(sessionId, files) {
  return appendImageFiles(sessionId, files, "masterShots");
}

export function addShots(sessionId, files) {
  return appendImageFiles(sessionId, files, "shots");
}

export function setShotSheet(sessionId, fileOrList) {
  const session = sessions.get(sessionId);
  if (!session) {
    throw new Error("Session not found.");
  }

  const list =
    fileOrList == null
      ? []
      : typeof fileOrList.length === "number" && typeof fileOrList !== "string"
        ? Array.from(fileOrList)
        : [fileOrList];

  if (list.length === 0) {
    return {
      session: cloneSession(session),
      sheet: cloneFile(session.shotSheet),
      rejected: [],
    };
  }

  if (list.length > 1) {
    return {
      session: cloneSession(session),
      sheet: cloneFile(session.shotSheet),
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
      session: cloneSession(session),
      sheet: cloneFile(session.shotSheet),
      rejected: [{ name: file?.name || "file", reason: check.reason }],
    };
  }

  if (session.shotSheet) {
    revokeObjectUrl(session.shotSheet);
  }

  const entry = {
    id: makeId("sheet"),
    name: file.name,
    size: file.size,
    type: file.type || "",
    url: "",
    addedAt: nowIso(),
  };

  session.shotSheet = entry;
  session.updatedAt = nowIso();
  notify();

  return {
    session: cloneSession(session),
    sheet: cloneFile(entry),
    rejected: [],
  };
}

export function removeFile(sessionId, fileId) {
  const session = sessions.get(sessionId);
  if (!session) {
    throw new Error("Session not found.");
  }

  let removed = null;

  const masterIndex = session.masterShots.findIndex((item) => item.id === fileId);
  if (masterIndex !== -1) {
    [removed] = session.masterShots.splice(masterIndex, 1);
  }

  if (!removed) {
    const shotIndex = session.shots.findIndex((item) => item.id === fileId);
    if (shotIndex !== -1) {
      [removed] = session.shots.splice(shotIndex, 1);
    }
  }

  if (!removed && session.shotSheet && session.shotSheet.id === fileId) {
    removed = session.shotSheet;
    session.shotSheet = null;
  }

  if (removed) {
    revokeObjectUrl(removed);
    session.updatedAt = nowIso();
    notify();
  }

  return {
    session: cloneSession(session),
    removed: cloneFile(removed),
  };
}
