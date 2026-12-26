import { useCallback, useEffect, useRef, useState } from "react";
import {
  formatRejectedMessage,
  validateImageFile,
  validateSheetFile,
} from "../features/query/fileValidation";
import QueryFilesView from "../features/query/QueryFilesView";
import QuerySourceView from "../features/query/QuerySourceView";
import WorkspaceShell from "../features/query/WorkspaceShell";
import {
  navigate,
  queryFilesRoute,
  querySourceRoute,
  replaceRoute,
  ROUTES,
} from "../router";
import {
  addMasterShots,
  addShots,
  createSession,
  getSession,
  removeFile,
  renameSession,
  setShotSheet,
} from "../services/queryStore";

function makeDraftSession() {
  return {
    id: null,
    title: "Untitled query session",
    createdAt: null,
    updatedAt: null,
    masterShots: [],
    shotSheet: null,
    shots: [],
  };
}

function emptyUploadState() {
  return {
    active: false,
    done: 0,
    total: 0,
    failedFiles: [],
    error: "",
    rejected: [],
  };
}

export default function Workspace({ mode, sessionId = null }) {
  const [session, setSession] = useState(() =>
    mode === "queryDraft" ? makeDraftSession() : null,
  );
  const [loadStatus, setLoadStatus] = useState(() =>
    mode === "querySource" || mode === "queryFiles" ? "loading" : "ready",
  );
  const [loadError, setLoadError] = useState("");
  const [loadNotFound, setLoadNotFound] = useState(false);

  const [masterUpload, setMasterUpload] = useState(emptyUploadState);
  const [shotUpload, setShotUpload] = useState(emptyUploadState);
  const [sheetUploading, setSheetUploading] = useState(false);
  const [sheetError, setSheetError] = useState("");
  const [removeError, setRemoveError] = useState("");
  const [removingIds, setRemovingIds] = useState(() => new Set());

  const activeSessionIdRef = useRef(sessionId);
  const creatingPromiseRef = useRef(null);
  const mutationQueueRef = useRef(Promise.resolve());
  const sessionRef = useRef(session);
  const masterInFlightCountRef = useRef(0);
  const shotInFlightCountRef = useRef(0);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  const fetchSession = useCallback(async (id) => {
    setLoadStatus("loading");
    setLoadError("");
    setLoadNotFound(false);
    try {
      const loaded = await getSession(id);
      if (activeSessionIdRef.current !== id) return;
      setSession(loaded);
      sessionRef.current = loaded;
      setLoadStatus("ready");
    } catch (err) {
      if (activeSessionIdRef.current !== id) return;
      if (err?.status === 404) {
        setLoadNotFound(true);
      }
      setLoadError(err?.message || "Could not load session.");
      setLoadStatus("error");
    }
  }, []);

  useEffect(() => {
    activeSessionIdRef.current = sessionId;

    if (mode === "queryDraft") {
      creatingPromiseRef.current = null;
      const draft = makeDraftSession();
      setSession(draft);
      sessionRef.current = draft;
      setLoadStatus("ready");
      setLoadError("");
      setLoadNotFound(false);
      setMasterUpload(emptyUploadState());
      setShotUpload(emptyUploadState());
      setSheetError("");
      setRemoveError("");
      setRemovingIds(new Set());
      return;
    }

    if (mode !== "querySource" && mode !== "queryFiles") {
      setLoadStatus("ready");
      setLoadError("");
      setLoadNotFound(false);
      return;
    }

    // Skip redundant fetch if we just lazily created this exact session.
    if (sessionRef.current && sessionRef.current.id === sessionId) {
      setLoadStatus("ready");
      setLoadError("");
      setLoadNotFound(false);
      return;
    }

    setMasterUpload(emptyUploadState());
    setShotUpload(emptyUploadState());
    setSheetError("");
    setRemoveError("");
    setRemovingIds(new Set());
    fetchSession(sessionId);
  }, [mode, sessionId, fetchSession]);

  function enqueueMutation(task) {
    const next = mutationQueueRef.current.then(task, task);
    mutationQueueRef.current = next.catch(() => {});
    return next;
  }

  async function ensureSessionId(initialTitle) {
    const existingId = sessionRef.current?.id || activeSessionIdRef.current;
    if (existingId) return existingId;

    if (!creatingPromiseRef.current) {
      creatingPromiseRef.current = createSession(
        initialTitle ? { title: initialTitle } : {},
      )
        .then((created) => {
          activeSessionIdRef.current = created.id;
          sessionRef.current = created;
          setSession(created);
          replaceRoute(querySourceRoute(created.id));
          return created.id;
        })
        .finally(() => {
          creatingPromiseRef.current = null;
        });
    }
    return creatingPromiseRef.current;
  }

  async function handleRename(newTitle) {
    const existingId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!existingId) {
      await ensureSessionId(newTitle);
      return;
    }
    await enqueueMutation(async () => {
      const updated = await renameSession(existingId, newTitle);
      if (activeSessionIdRef.current === updated.id) {
        sessionRef.current = updated;
        setSession(updated);
      }
    });
  }

  function runImageUpload(kind, fileList, { isRetry = false } = {}) {
    const isMaster = kind === "master";
    const setUpload = isMaster ? setMasterUpload : setShotUpload;
    const inFlightRef = isMaster ? masterInFlightCountRef : shotInFlightCountRef;
    const apiFn = isMaster ? addMasterShots : addShots;

    const rawFiles = Array.from(fileList || []);
    if (rawFiles.length === 0) return;

    const validFiles = [];
    const localRejected = [];
    for (const file of rawFiles) {
      const check = validateImageFile(file);
      if (!check.valid) {
        localRejected.push({ name: file?.name || "file", reason: check.reason });
      } else {
        validFiles.push(file);
      }
    }

    if (validFiles.length === 0) {
      setUpload((prev) => ({
        ...prev,
        rejected: localRejected,
      }));
      return;
    }

    inFlightRef.current += 1;
    setUpload((prev) => ({
      active: true,
      done: prev.active ? prev.done : 0,
      total: prev.active ? prev.total + validFiles.length : validFiles.length,
      failedFiles: isRetry ? [] : prev.failedFiles,
      error: isRetry ? "" : prev.error,
      rejected: localRejected,
    }));

    enqueueMutation(async () => {
      let targetId;
      try {
        targetId = await ensureSessionId();
      } catch (err) {
        const message = err?.message || "Could not create session.";
        setUpload((prev) => ({
          ...prev,
          done: prev.done + validFiles.length,
          failedFiles: [...prev.failedFiles, ...validFiles],
          error: message,
        }));
        return;
      }

      let lastProcessed = 0;
      const result = await apiFn(targetId, validFiles, {
        onGroupDone: ({ session: updatedSession, rejected, failed, processed, error }) => {
          const delta = processed - lastProcessed;
          lastProcessed = processed;

          if (updatedSession && activeSessionIdRef.current === updatedSession.id) {
            sessionRef.current = updatedSession;
            setSession(updatedSession);
          }

          setUpload((prev) => ({
            ...prev,
            done: prev.done + delta,
            failedFiles: failed.length > 0 ? [...prev.failedFiles, ...failed] : prev.failedFiles,
            error: error || prev.error,
            rejected: rejected.length > 0 ? [...prev.rejected, ...rejected] : prev.rejected,
          }));
        },
      });

      if (result.session && activeSessionIdRef.current === result.session.id) {
        sessionRef.current = result.session;
        setSession(result.session);
      }
    }).finally(() => {
      inFlightRef.current = Math.max(0, inFlightRef.current - 1);
      if (inFlightRef.current === 0) {
        setUpload((prev) => ({
          ...prev,
          active: false,
        }));
      }
    });
  }

  function handleAddMasterShots(fileList) {
    runImageUpload("master", fileList);
  }

  function handleRetryMasterShots() {
    if (masterUpload.active || masterUpload.failedFiles.length === 0) return;
    runImageUpload("master", masterUpload.failedFiles, { isRetry: true });
  }

  function handleAddShots(fileList) {
    runImageUpload("shot", fileList);
  }

  function handleRetryShots() {
    if (shotUpload.active || shotUpload.failedFiles.length === 0) return;
    runImageUpload("shot", shotUpload.failedFiles, { isRetry: true });
  }

  function handleSetShotSheet(fileList) {
    const list = Array.from(fileList || []);
    if (list.length === 0) return;
    if (list.length > 1) {
      setSheetError("Choose only one shot division sheet.");
      return;
    }
    const check = validateSheetFile(list[0]);
    if (!check.valid) {
      setSheetError(formatRejectedMessage([{ name: list[0].name, reason: check.reason }], "sheet"));
      return;
    }

    setSheetError("");
    setSheetUploading(true);
    enqueueMutation(async () => {
      try {
        const targetId = await ensureSessionId();
        const result = await setShotSheet(targetId, list);
        if (result.rejected.length > 0) {
          setSheetError(formatRejectedMessage(result.rejected, "sheet"));
          return;
        }
        if (result.session && activeSessionIdRef.current === result.session.id) {
          sessionRef.current = result.session;
          setSession(result.session);
        }
      } catch (err) {
        setSheetError(err?.message || "Could not upload shot division sheet.");
      }
    }).finally(() => {
      setSheetUploading(false);
    });
  }

  function handleRemoveFile(fileId) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;

    setRemoveError("");
    setRemovingIds((prev) => {
      const next = new Set(prev);
      next.add(fileId);
      return next;
    });

    enqueueMutation(async () => {
      try {
        const result = await removeFile(targetId, fileId);
        if (result.session && activeSessionIdRef.current === result.session.id) {
          sessionRef.current = result.session;
          setSession(result.session);
        }
      } catch (err) {
        setRemoveError(err?.message || "Could not remove file.");
      }
    }).finally(() => {
      setRemovingIds((prev) => {
        const next = new Set(prev);
        next.delete(fileId);
        return next;
      });
    });
  }

  const activeItem =
    mode === "queryDraft" || mode === "querySource" || mode === "queryFiles"
      ? "query"
      : mode === "batch"
        ? "batch"
        : mode === "project"
          ? "project"
          : null;

  function handleSelectItem(key) {
    if (key === "query") {
      if (mode === "queryDraft" || mode === "querySource" || mode === "queryFiles") return;
      navigate(ROUTES.workspaceQuery);
      return;
    }
    if (key === "batch") {
      navigate(ROUTES.workspaceBatch);
      return;
    }
    if (key === "project") {
      navigate(ROUTES.workspaceProject);
    }
  }

  function renderLoadError() {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 px-8 text-center">
        <p className="font-display text-[28px] text-ivory">
          {loadNotFound ? "Session not found" : "Could not load session"}
        </p>
        <p className="max-w-md text-[13.5px] text-muted">
          {loadNotFound
            ? "This query session does not exist or was deleted."
            : loadError}
        </p>
        <div className="flex items-center gap-3 pt-1">
          {!loadNotFound && sessionId ? (
            <button
              type="button"
              onClick={() => fetchSession(sessionId)}
              className="rounded-lg bg-amber px-4 py-2 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
            >
              Retry
            </button>
          ) : (
            <button
              type="button"
              onClick={() => navigate(ROUTES.workspaceQuery)}
              className="rounded-lg bg-amber px-4 py-2 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
            >
              New query session
            </button>
          )}
          <button
            type="button"
            onClick={() => navigate(ROUTES.dashboard)}
            className="rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-ivory/40 hover:text-ivory"
          >
            Dashboard
          </button>
        </div>
      </div>
    );
  }

  let content = null;

  if (mode === "empty") {
    content = <div className="flex-1" />;
  } else if (mode === "batch" || mode === "project") {
    content = (
      <div className="flex flex-1 items-center justify-center px-8">
        <p className="text-[15px] text-muted">Not built yet</p>
      </div>
    );
  } else if (loadStatus === "loading") {
    content = (
      <div className="flex flex-1 items-center justify-center px-8">
        <p className="text-[14px] text-muted">Loading session...</p>
      </div>
    );
  } else if (loadStatus === "error" || !session) {
    content = renderLoadError();
  } else if (mode === "queryDraft" || mode === "querySource") {
    content = (
      <QuerySourceView
        key={session.id || "draft"}
        session={session}
        masterUpload={masterUpload}
        sheetUploading={sheetUploading}
        sheetError={sheetError}
        removeError={removeError}
        removingIds={removingIds}
        onRename={handleRename}
        onAddMasterShots={handleAddMasterShots}
        onRetryMasterShots={handleRetryMasterShots}
        onSetShotSheet={handleSetShotSheet}
        onRemoveFile={handleRemoveFile}
        onContinue={() => {
          if (session.id) navigate(queryFilesRoute(session.id));
        }}
      />
    );
  } else if (mode === "queryFiles") {
    content = (
      <QueryFilesView
        key={session.id}
        session={session}
        shotUpload={shotUpload}
        removeError={removeError}
        removingIds={removingIds}
        onRename={handleRename}
        onBackToSource={() => navigate(querySourceRoute(session.id))}
        onAddShots={handleAddShots}
        onRetryShots={handleRetryShots}
        onRemoveFile={handleRemoveFile}
      />
    );
  }

  return (
    <WorkspaceShell activeItem={activeItem} onSelectItem={handleSelectItem}>
      {content}
    </WorkspaceShell>
  );
}
