import { useCallback, useEffect, useRef, useState } from "react";
import {
  formatRejectedMessage,
  validateImageFile,
  validateSheetFile,
} from "../features/query/fileValidation";
import QueryCheckView from "../features/query/QueryCheckView";
import QueryFilesView from "../features/query/QueryFilesView";
import QueryRecheckView from "../features/query/QueryRecheckView";
import QueryRedoView from "../features/query/QueryRedoView";
import QuerySourceView from "../features/query/QuerySourceView";
import QueryStepBar from "../features/query/QueryStepBar";
import WorkspaceShell from "../features/query/WorkspaceShell";
import {
  batchStudioRoute,
  navigate,
  projectStudioRoute,
  queryCheckRoute,
  queryFilesRoute,
  queryRecheckRoute,
  queryRedoRoute,
  querySourceRoute,
  replaceRoute,
  ROUTES,
} from "../router";
import { createBatch } from "../services/batchApi";
import { createProject } from "../services/projectApi";
import {
  addMasterShots,
  addRedoPromptTakes,
  addShots,
  createNextPromptVersion,
  createRedoPrompts,
  createSession,
  deleteRedoPrompt,
  getLatestRun,
  getPlan,
  getSession,
  linkPlanScene,
  linkPlanShot,
  listRedoPrompts,
  recheckRedoPrompt,
  removeFile,
  renameSession,
  startRun,
  updateRedoPrompt,
  updateRedoTake,
  updateRunResult,
  uploadSheets,
} from "../services/queryStore";

const RUN_POLL_INTERVAL_MS = 1500;

function makeDraftSession() {
  return {
    id: null,
    title: "Untitled query session",
    createdAt: null,
    updatedAt: null,
    masterShots: [],
    shotSheet: null,
    masterSheet: null,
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

export default function Workspace({ mode, sessionId = null, promptId = null }) {
  const [session, setSession] = useState(() =>
    mode === "queryDraft" ? makeDraftSession() : null,
  );
  const [loadStatus, setLoadStatus] = useState(() =>
    mode === "querySource" ||
    mode === "queryFiles" ||
    mode === "queryCheck" ||
    mode === "queryRedo" ||
    mode === "queryRecheck"
      ? "loading"
      : "ready",
  );
  const [loadError, setLoadError] = useState("");
  const [loadNotFound, setLoadNotFound] = useState(false);

  const [masterUpload, setMasterUpload] = useState(emptyUploadState);
  const [shotUpload, setShotUpload] = useState(emptyUploadState);
  const [sheetUploading, setSheetUploading] = useState(false);
  const [sheetError, setSheetError] = useState("");
  const [plan, setPlan] = useState(null);
  const [planError, setPlanError] = useState("");
  const [removeError, setRemoveError] = useState("");
  const [removingIds, setRemovingIds] = useState(() => new Set());

  const [startingRun, setStartingRun] = useState(false);
  const [startRunError, setStartRunError] = useState("");
  const [run, setRun] = useState(null);
  const [runStatus, setRunStatus] = useState("idle"); // idle | loading | ready | none | error
  const [runError, setRunError] = useState("");
  const [resultErrors, setResultErrors] = useState({});

  const [redoPrompts, setRedoPrompts] = useState([]);
  const [redoStatus, setRedoStatus] = useState("idle"); // idle | loading | ready | error
  const [redoError, setRedoError] = useState("");
  const [creatingRedo, setCreatingRedo] = useState(false);
  const [createRedoError, setCreateRedoError] = useState("");
  const [takeUploads, setTakeUploads] = useState({});
  const [recheckingIds, setRecheckingIds] = useState({});
  const [recheckErrors, setRecheckErrors] = useState({});
  const [takeErrors, setTakeErrors] = useState({});
  const [creatingNext, setCreatingNext] = useState(false);
  const [nextError, setNextError] = useState("");
  const [creatingNavItem, setCreatingNavItem] = useState(null);
  const [navError, setNavError] = useState("");

  const activeSessionIdRef = useRef(sessionId);
  const creatingPromiseRef = useRef(null);
  const mutationQueueRef = useRef(Promise.resolve());
  const sessionRef = useRef(session);
  const runRef = useRef(run);
  const pendingResultSeqRef = useRef(new Map());
  const masterInFlightCountRef = useRef(0);
  const shotInFlightCountRef = useRef(0);
  const takeInFlightCountsRef = useRef({});
  const seededRunRef = useRef(null);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  useEffect(() => {
    runRef.current = run;
  }, [run]);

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
      setPlan(null);
      setPlanError("");
      setRemoveError("");
      setRemovingIds(new Set());
      return;
    }

    if (
      mode !== "querySource" &&
      mode !== "queryFiles" &&
      mode !== "queryCheck" &&
      mode !== "queryRedo" &&
      mode !== "queryRecheck"
    ) {
      setLoadStatus("ready");
      setLoadError("");
      setLoadNotFound(false);
      return;
    }

    // Skip redundant fetch if we just lazily created or already have this exact session loaded.
    if (sessionRef.current && sessionRef.current.id === sessionId) {
      setLoadStatus("ready");
      setLoadError("");
      setLoadNotFound(false);
      return;
    }

    setMasterUpload(emptyUploadState());
    setShotUpload(emptyUploadState());
    setSheetError("");
    setPlan(null);
    setPlanError("");
    setRemoveError("");
    setStartRunError("");
    setRemovingIds(new Set());
    fetchSession(sessionId);
  }, [mode, sessionId, fetchSession]);

  const fetchLatestRun = useCallback(async (id, { silent = false } = {}) => {
    if (!silent) {
      setRunStatus("loading");
      setRunError("");
    }
    try {
      const latest = await getLatestRun(id);
      if (activeSessionIdRef.current !== id) return null;
      setRun(latest);
      setRunStatus("ready");
      setRunError("");
      return latest;
    } catch (err) {
      if (activeSessionIdRef.current !== id) return null;
      if (err?.status === 404) {
        setRun(null);
        setRunStatus("none");
        setRunError("");
        return null;
      }
      setRunError(err?.message || "Cannot reach the IMG QA backend. Try again.");
      if (!silent) {
        setRunStatus("error");
      }
      return undefined;
    }
  }, []);

  const fetchPlan = useCallback(async (id) => {
    if (!id) return;
    try {
      const loaded = await getPlan(id);
      if (activeSessionIdRef.current !== id) return;
      setPlan(loaded);
      setPlanError("");
    } catch (err) {
      if (activeSessionIdRef.current !== id) return;
      setPlanError(err?.message || "Could not load shot sheet plan.");
    }
  }, []);

  useEffect(() => {
    if (
      (mode !== "querySource" && mode !== "queryFiles" && mode !== "queryCheck") ||
      !sessionId
    ) {
      return;
    }
    fetchPlan(sessionId);
  }, [mode, sessionId, fetchPlan]);

  const sessionIdLoaded = session?.id ?? null;
  const sessionShotCount = session?.shots?.length ?? 0;

  // Load latest run silently on all query steps so QueryStepBar ticks and enablement stay accurate.
  // Skip when the session is already loaded with 0 shots (a run cannot exist yet, avoids a 404).
  useEffect(() => {
    if (!sessionId) {
      setRun(null);
      setRunStatus("idle");
      setRunError("");
      return;
    }
    if (seededRunRef.current && seededRunRef.current.session_id === sessionId) {
      const seeded = seededRunRef.current;
      seededRunRef.current = null;
      setRun(seeded);
      setRunStatus("ready");
      setRunError("");
      return;
    }
    if (mode !== "queryCheck" && mode !== "queryRecheck") {
      if (sessionIdLoaded !== sessionId) return;
      if (sessionShotCount === 0) {
        setRun(null);
        setRunStatus("none");
        setRunError("");
        return;
      }
    }
    fetchLatestRun(sessionId, { silent: mode !== "queryCheck" });
  }, [mode, sessionId, sessionIdLoaded, sessionShotCount, fetchLatestRun]);

  // Poll latest run every 1.5s only while queued or running; stop on leave or completion.
  useEffect(() => {
    if (mode !== "queryCheck" || !sessionId) return undefined;
    const isActive = run?.status === "queued" || run?.status === "running";
    if (!isActive) return undefined;

    const timer = window.setInterval(() => {
      fetchLatestRun(sessionId, { silent: true });
    }, RUN_POLL_INTERVAL_MS);

    return () => {
      window.clearInterval(timer);
    };
  }, [mode, sessionId, run?.status, fetchLatestRun]);

  const fetchRedoPrompts = useCallback(async (id, { silent = false } = {}) => {
    if (!silent) {
      setRedoStatus("loading");
      setRedoError("");
    }
    try {
      const data = await listRedoPrompts(id);
      if (activeSessionIdRef.current !== id) return;
      setRedoPrompts(data.items);
      setRedoStatus("ready");
      setRedoError("");
    } catch (err) {
      if (activeSessionIdRef.current !== id) return;
      setRedoError(err?.message || "Could not load redo prompts.");
      if (!silent) {
        setRedoStatus("error");
      }
    }
  }, []);

  // Load redo prompts silently on all query steps so QueryStepBar ticks and counts stay accurate.
  useEffect(() => {
    if (!sessionId) {
      setRedoPrompts([]);
      setRedoStatus("idle");
      setRedoError("");
      return;
    }
    fetchRedoPrompts(sessionId, {
      silent: mode !== "queryRedo" && mode !== "queryRecheck",
    });
  }, [mode, sessionId, fetchRedoPrompts]);

  // Poll redo prompts every 1.5s while any take has check_status === "waiting".
  const hasWaitingTakes = redoPrompts.some((p) =>
    p.takes.some((t) => t.check_status === "waiting"),
  );
  useEffect(() => {
    if (
      (mode !== "queryRedo" && mode !== "queryRecheck") ||
      !sessionId ||
      !hasWaitingTakes
    ) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      fetchRedoPrompts(sessionId, { silent: true });
    }, RUN_POLL_INTERVAL_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [mode, sessionId, hasWaitingTakes, fetchRedoPrompts]);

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
        fetchPlan(result.session.id);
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

  function handleUploadSheets(fileList) {
    const list = Array.from(fileList || []);
    if (list.length === 0) return;

    const validFiles = [];
    const localRejected = [];
    for (const file of list) {
      const check = validateSheetFile(file);
      if (!check.valid) {
        localRejected.push({ name: file?.name || "file", reason: check.reason });
      } else {
        validFiles.push(file);
      }
    }

    if (validFiles.length === 0) {
      setSheetError(formatRejectedMessage(localRejected, "sheet"));
      return;
    }

    setSheetError("");
    setSheetUploading(true);
    enqueueMutation(async () => {
      try {
        const targetId = await ensureSessionId();
        const result = await uploadSheets(targetId, validFiles);
        if (result.session && activeSessionIdRef.current === result.session.id) {
          sessionRef.current = result.session;
          setSession(result.session);
          await fetchPlan(result.session.id);
        }
        const allRejected = [...localRejected, ...(result.rejected || [])];
        if (allRejected.length > 0) {
          setSheetError(formatRejectedMessage(allRejected, "sheet"));
        }
      } catch (err) {
        setSheetError(err?.message || "Could not upload shot division sheets.");
      }
    }).finally(() => {
      setSheetUploading(false);
    });
  }

  function handleLinkSceneMaster(scene, masterId) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;
    setPlanError("");
    enqueueMutation(async () => {
      try {
        const updated = await linkPlanScene(targetId, scene, masterId);
        if (activeSessionIdRef.current === targetId) {
          setPlan(updated);
        }
      } catch (err) {
        if (activeSessionIdRef.current === targetId) {
          setPlanError(err?.message || "Could not link master shot to scene.");
        }
      }
    });
  }

  function handleLinkShotFile(number, fileId) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;
    setPlanError("");
    enqueueMutation(async () => {
      try {
        const updated = await linkPlanShot(targetId, number, fileId);
        if (activeSessionIdRef.current === targetId) {
          setPlan(updated);
        }
      } catch (err) {
        if (activeSessionIdRef.current === targetId) {
          setPlanError(err?.message || "Could not link image to shot.");
        }
      }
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
          await fetchPlan(result.session.id);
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

  function applyLocalResultPatch(fileId, patch) {
    setRun((prev) => {
      if (!prev) return prev;
      const next = {
        ...prev,
        results: prev.results.map((r) =>
          r.file_id === fileId
            ? {
                ...r,
                ...patch,
                ...(Object.prototype.hasOwnProperty.call(patch, "master_id")
                  ? { sort_status: patch.master_id ? "sorted" : null }
                  : {}),
              }
            : r,
        ),
      };
      runRef.current = next;
      return next;
    });
  }

  function handleUpdateResult(fileId, patch) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    const currentRun = runRef.current;
    if (!targetId || !currentRun) return;

    const prevResult = currentRun.results.find((r) => r.file_id === fileId);
    if (!prevResult) return;

    const fieldKeys = Object.keys(patch);
    const rollbackValues = {};
    for (const key of fieldKeys) {
      rollbackValues[key] = prevResult[key];
      if (key === "master_id") {
        rollbackValues.sort_status = prevResult.sort_status;
      }
    }

    // Track per-(fileId, field) sequence so rapid clicks never clobber newer optimistic edits.
    const opSeqs = {};
    for (const key of fieldKeys) {
      const mapKey = `${fileId}:${key}`;
      const nextSeq = (pendingResultSeqRef.current.get(mapKey) ?? 0) + 1;
      pendingResultSeqRef.current.set(mapKey, nextSeq);
      opSeqs[key] = nextSeq;
    }

    // Optimistic update immediately
    applyLocalResultPatch(fileId, patch);
    setResultErrors((prev) => {
      if (!prev[fileId]) return prev;
      const next = { ...prev };
      delete next[fileId];
      return next;
    });

    return enqueueMutation(async () => {
      try {
        const updatedRun = await updateRunResult(targetId, fileId, patch);
        if (activeSessionIdRef.current !== targetId || !updatedRun) return;

        // Apply authoritative server run, while preserving any newer queued optimistic field values.
        setRun((current) => {
          if (!current) return updatedRun;
          const mergedResults = updatedRun.results.map((serverItem) => {
            const localItem = current.results.find((r) => r.file_id === serverItem.file_id);
            if (!localItem) return serverItem;
            const merged = { ...serverItem };
            for (const key of ["verdict", "reason", "master_id"]) {
              const mapKey = `${serverItem.file_id}:${key}`;
              const activeSeq = pendingResultSeqRef.current.get(mapKey) ?? 0;
              if (serverItem.file_id === fileId && Object.prototype.hasOwnProperty.call(opSeqs, key)) {
                if (activeSeq > opSeqs[key]) {
                  merged[key] = localItem[key];
                  if (key === "master_id") merged.sort_status = localItem.sort_status;
                }
              } else if (activeSeq > 0) {
                merged[key] = localItem[key];
                if (key === "master_id") merged.sort_status = localItem.sort_status;
              }
            }
            return merged;
          });
          const next = { ...updatedRun, results: mergedResults };
          runRef.current = next;
          return next;
        });
      } catch (err) {
        if (activeSessionIdRef.current !== targetId) return;
        // Revert only fields not superseded by a newer queued click.
        const revert = {};
        for (const key of fieldKeys) {
          const mapKey = `${fileId}:${key}`;
          if ((pendingResultSeqRef.current.get(mapKey) ?? 0) === opSeqs[key]) {
            revert[key] = rollbackValues[key];
            if (key === "master_id") revert.sort_status = rollbackValues.sort_status;
          }
        }
        if (Object.keys(revert).length > 0) {
          setRun((prev) => {
            if (!prev) return prev;
            const next = {
              ...prev,
              results: prev.results.map((r) =>
                r.file_id === fileId ? { ...r, ...revert } : r,
              ),
            };
            runRef.current = next;
            return next;
          });
        }
        setResultErrors((prev) => ({
          ...prev,
          [fileId]: err?.message || "Could not save change.",
        }));
        throw err;
      } finally {
        for (const key of fieldKeys) {
          const mapKey = `${fileId}:${key}`;
          if ((pendingResultSeqRef.current.get(mapKey) ?? 0) === opSeqs[key]) {
            pendingResultSeqRef.current.delete(mapKey);
          }
        }
      }
    });
  }

  async function handleStartCheck(note) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId || startingRun) return;
    setStartingRun(true);
    setStartRunError("");
    setResultErrors({});
    try {
      const createdRun = await startRun(targetId, { note });
      seededRunRef.current = createdRun;
      setRun(createdRun);
      setRunStatus("ready");
      setRunError("");
      navigate(queryCheckRoute(targetId));
    } catch (err) {
      setStartRunError(err?.message || "Could not start check.");
    } finally {
      setStartingRun(false);
    }
  }

  async function handleCreateRedoPrompts({ mode: redoMode, fileIds, instruction }) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId || creatingRedo) return false;
    setCreatingRedo(true);
    setCreateRedoError("");
    try {
      const { items } = await createRedoPrompts(targetId, {
        mode: redoMode,
        fileIds,
        instruction,
      });
      setRedoPrompts((prev) => [...prev, ...items]);
      setRedoStatus("ready");
      navigate(queryRedoRoute(targetId));
      return true;
    } catch (err) {
      setCreateRedoError(err?.message || "Could not create redo prompts.");
      return false;
    } finally {
      setCreatingRedo(false);
    }
  }

  async function handleSavePromptText(promptId, text) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;
    const updated = await updateRedoPrompt(targetId, promptId, text);
    if (activeSessionIdRef.current === targetId && updated) {
      setRedoPrompts((prev) =>
        prev.map((p) => (p.id === promptId ? updated : p)),
      );
    }
  }

  async function handleDeletePrompt(promptId) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;
    await deleteRedoPrompt(targetId, promptId);
    if (activeSessionIdRef.current === targetId) {
      setRedoPrompts((prev) => prev.filter((p) => p.id !== promptId));
    }
  }

  function updatePromptUploadState(promptId, updater) {
    setTakeUploads((prev) => {
      const current = prev[promptId] || emptyUploadState();
      return {
        ...prev,
        [promptId]: updater(current),
      };
    });
  }

  function runTakeUpload(promptId, fileList, { isRetry = false } = {}) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;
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
      updatePromptUploadState(promptId, (prev) => ({
        ...prev,
        rejected: localRejected,
      }));
      return;
    }

    takeInFlightCountsRef.current[promptId] =
      (takeInFlightCountsRef.current[promptId] ?? 0) + 1;

    updatePromptUploadState(promptId, (prev) => ({
      active: true,
      done: prev.active ? prev.done : 0,
      total: prev.active ? prev.total + validFiles.length : validFiles.length,
      failedFiles: isRetry ? [] : prev.failedFiles,
      error: isRetry ? "" : prev.error,
      rejected: localRejected,
    }));

    enqueueMutation(async () => {
      let lastProcessed = 0;
      const result = await addRedoPromptTakes(targetId, promptId, validFiles, {
        onGroupDone: ({ prompt, rejected, failed, processed, error }) => {
          const delta = processed - lastProcessed;
          lastProcessed = processed;

          if (prompt && activeSessionIdRef.current === targetId) {
            setRedoPrompts((prev) =>
              prev.map((p) => (p.id === promptId ? prompt : p)),
            );
          }

          updatePromptUploadState(promptId, (prev) => ({
            ...prev,
            done: prev.done + delta,
            failedFiles: failed.length > 0 ? [...prev.failedFiles, ...failed] : prev.failedFiles,
            error: error || prev.error,
            rejected: rejected.length > 0 ? [...prev.rejected, ...rejected] : prev.rejected,
          }));
        },
      });

      if (result.prompt && activeSessionIdRef.current === targetId) {
        setRedoPrompts((prev) =>
          prev.map((p) => (p.id === promptId ? result.prompt : p)),
        );
      }
    }).finally(() => {
      const nextCount = Math.max(0, (takeInFlightCountsRef.current[promptId] ?? 1) - 1);
      takeInFlightCountsRef.current[promptId] = nextCount;
      if (nextCount === 0) {
        updatePromptUploadState(promptId, (prev) => ({
          ...prev,
          active: false,
        }));
      }
    });
  }

  function handleRetryTakes(promptId) {
    const state = takeUploads[promptId];
    if (!state || state.active || state.failedFiles.length === 0) return;
    runTakeUpload(promptId, state.failedFiles, { isRetry: true });
  }

  async function handleRecheckPrompt(targetPromptId, { openView = false } = {}) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId || recheckingIds[targetPromptId]) return;
    setRecheckingIds((prev) => ({ ...prev, [targetPromptId]: true }));
    setRecheckErrors((prev) => {
      if (!prev[targetPromptId]) return prev;
      const next = { ...prev };
      delete next[targetPromptId];
      return next;
    });
    try {
      const updated = await recheckRedoPrompt(targetId, targetPromptId);
      if (activeSessionIdRef.current === targetId && updated) {
        setRedoPrompts((prev) =>
          prev.map((p) => (p.id === targetPromptId ? updated : p)),
        );
      }
      if (openView) {
        navigate(queryRecheckRoute(targetId, targetPromptId));
      }
    } catch (err) {
      setRecheckErrors((prev) => ({
        ...prev,
        [targetPromptId]: err?.message || "Could not start recheck.",
      }));
    } finally {
      setRecheckingIds((prev) => {
        const next = { ...prev };
        delete next[targetPromptId];
        return next;
      });
    }
  }

  function handleUpdateTake(targetPromptId, takeId, patch) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId) return;
    setTakeErrors((prev) => {
      if (!prev[takeId]) return prev;
      const next = { ...prev };
      delete next[takeId];
      return next;
    });
    enqueueMutation(async () => {
      try {
        const updated = await updateRedoTake(targetId, targetPromptId, takeId, patch);
        if (activeSessionIdRef.current === targetId && updated) {
          setRedoPrompts((prev) =>
            prev.map((p) => (p.id === targetPromptId ? updated : p)),
          );
        }
      } catch (err) {
        if (activeSessionIdRef.current !== targetId) return;
        setTakeErrors((prev) => ({
          ...prev,
          [takeId]: err?.message || "Could not save take update.",
        }));
      }
    });
  }

  async function handleCreateNextVersion(targetPromptId, instruction) {
    const targetId = sessionRef.current?.id || activeSessionIdRef.current;
    if (!targetId || creatingNext) return false;
    setCreatingNext(true);
    setNextError("");
    try {
      const updated = await createNextPromptVersion(targetId, targetPromptId, {
        instruction,
      });
      if (activeSessionIdRef.current === targetId && updated) {
        setRedoPrompts((prev) =>
          prev.map((p) => (p.id === targetPromptId ? updated : p)),
        );
      }
      return true;
    } catch (err) {
      setNextError(err?.message || "Could not create next prompt version.");
      return false;
    } finally {
      setCreatingNext(false);
    }
  }

  async function handleSelectItem(key) {
    if (key === "query" || creatingNavItem) return;
    setNavError("");
    setCreatingNavItem(key);
    try {
      if (key === "batch") {
        const batch = await createBatch();
        navigate(batchStudioRoute(batch.batch_id));
      } else if (key === "project") {
        const project = await createProject();
        navigate(projectStudioRoute(project.project_id));
      }
    } catch (err) {
      setNavError(err?.message || "Could not start a new session.");
    } finally {
      setCreatingNavItem(null);
    }
  }

  function handleSelectStep(stepNum) {
    const id = session?.id || sessionId;
    if (stepNum === 1) {
      navigate(id ? querySourceRoute(id) : ROUTES.studioQuery);
      return;
    }
    if (!id) return;
    if (stepNum === 2) {
      navigate(queryFilesRoute(id));
    } else if (stepNum === 3) {
      navigate(queryCheckRoute(id));
    } else if (stepNum === 4) {
      navigate(queryRedoRoute(id));
    }
  }

  const currentStep =
    mode === "queryFiles"
      ? 2
      : mode === "queryCheck"
        ? 3
        : mode === "queryRedo" || mode === "queryRecheck"
          ? 4
          : 1;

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

  if (loadStatus === "loading") {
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
        plan={plan}
        planError={planError}
        masterUpload={masterUpload}
        sheetUploading={sheetUploading}
        sheetError={sheetError}
        removeError={removeError}
        removingIds={removingIds}
        onRename={handleRename}
        onAddMasterShots={handleAddMasterShots}
        onRetryMasterShots={handleRetryMasterShots}
        onUploadSheets={handleUploadSheets}
        onLinkSceneMaster={handleLinkSceneMaster}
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
        plan={plan}
        planError={planError}
        shotUpload={shotUpload}
        removeError={removeError}
        removingIds={removingIds}
        startingRun={startingRun}
        startRunError={startRunError}
        onRename={handleRename}
        onBackToSource={() => navigate(querySourceRoute(session.id))}
        onAddShots={handleAddShots}
        onRetryShots={handleRetryShots}
        onRemoveFile={handleRemoveFile}
        onLinkShotFile={handleLinkShotFile}
        onStartCheck={handleStartCheck}
      />
    );
  } else if (mode === "queryCheck") {
    content = (
      <QueryCheckView
        key={session.id}
        session={session}
        plan={plan}
        run={run}
        runStatus={runStatus}
        runError={runError}
        resultErrors={resultErrors}
        redoPromptCount={redoPrompts.length}
        creatingRedo={creatingRedo}
        createRedoError={createRedoError}
        startingRun={startingRun}
        startRunError={startRunError}
        onRetryLoad={() => fetchLatestRun(session.id)}
        onRename={handleRename}
        onBackToFiles={() => navigate(queryFilesRoute(session.id))}
        onOpenRedo={() => navigate(queryRedoRoute(session.id))}
        onCheckAgain={() => handleStartCheck("")}
        onUpdateResult={handleUpdateResult}
        onCreateRedoPrompts={handleCreateRedoPrompts}
      />
    );
  } else if (mode === "queryRedo") {
    content = (
      <QueryRedoView
        key={session.id}
        session={session}
        prompts={redoPrompts}
        redoStatus={redoStatus}
        redoError={redoError}
        takeUploads={takeUploads}
        recheckingIds={recheckingIds}
        recheckErrors={recheckErrors}
        onRetryLoad={() => fetchRedoPrompts(session.id)}
        onRename={handleRename}
        onBackToCheck={() => navigate(queryCheckRoute(session.id))}
        onSavePromptText={handleSavePromptText}
        onDeletePrompt={handleDeletePrompt}
        onUploadTakes={(targetPromptId, files) => runTakeUpload(targetPromptId, files)}
        onRetryTakes={handleRetryTakes}
        onRecheckAndOpen={(targetPromptId) =>
          handleRecheckPrompt(targetPromptId, { openView: true })
        }
        onOpenRecheck={(targetPromptId) =>
          navigate(queryRecheckRoute(session.id, targetPromptId))
        }
      />
    );
  } else if (mode === "queryRecheck") {
    const activePrompt = redoPrompts.find((p) => p.id === promptId) ?? null;
    content = (
      <QueryRecheckView
        key={`${session.id}-${promptId}`}
        session={session}
        run={run}
        prompt={activePrompt}
        redoStatus={redoStatus}
        redoError={redoError}
        uploadState={takeUploads[promptId]}
        rechecking={Boolean(recheckingIds[promptId])}
        recheckError={recheckErrors[promptId] || ""}
        takeErrors={takeErrors}
        creatingNext={creatingNext}
        nextError={nextError}
        onRetryLoad={() => fetchRedoPrompts(session.id)}
        onRename={handleRename}
        onBackToRedo={() => navigate(queryRedoRoute(session.id))}
        onRecheck={() => handleRecheckPrompt(promptId)}
        onUpdateTake={(takeId, patch) => handleUpdateTake(promptId, takeId, patch)}
        onCreateNext={(instruction) => handleCreateNextVersion(promptId, instruction)}
        onUploadTakes={(files) => runTakeUpload(promptId, files)}
        onRetryTakes={() => handleRetryTakes(promptId)}
      />
    );
  }

  const stepBar =
    loadStatus === "ready" && session ? (
      <QueryStepBar
        currentStep={currentStep}
        hasSessionId={Boolean(session.id)}
        hasMaster={(session.masterShots?.length ?? 0) > 0}
        hasShots={(session.shots?.length ?? 0) > 0}
        run={run}
        redoPrompts={redoPrompts}
        onSelectStep={handleSelectStep}
      />
    ) : null;

  return (
    <WorkspaceShell
      activeItem="query"
      onSelectItem={handleSelectItem}
      creatingItem={creatingNavItem}
      navError={navError}
      topBar={stepBar}
    >
      {content}
    </WorkspaceShell>
  );
}
