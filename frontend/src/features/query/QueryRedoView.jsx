import { useEffect, useId, useRef, useState } from "react";
import SessionTitleEditor from "./SessionTitleEditor";
import { formatRejectedMessage, IMAGE_ACCEPT } from "./fileValidation";
import { getSolvedTake } from "./shotDisplay";

function BackIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M19 12H5M11 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

const REDO_FILTERS = [
  { value: "all", label: "All" },
  { value: "open", label: "Open" },
  { value: "solved", label: "Solved" },
];

const EMPTY_UPLOAD = {
  active: false,
  done: 0,
  total: 0,
  failedFiles: [],
  error: "",
  rejected: [],
};

function RedoPromptCard({
  prompt,
  shotsById,
  masterById,
  uploadState,
  rechecking,
  recheckError,
  onSaveText,
  onDelete,
  onUploadTakes,
  onRetryTakes,
  onRecheckAndOpen,
  onOpenRecheck,
}) {
  const textareaId = useId();
  const uploadInputId = useId();
  const uploadInputRef = useRef(null);

  const [textDraft, setTextDraft] = useState(prompt.text || "");
  const [savingText, setSavingText] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [savedNote, setSavedNote] = useState(false);

  const [copied, setCopied] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  useEffect(() => {
    setTextDraft(prompt.text || "");
  }, [prompt.text]);

  const textDirty = textDraft !== (prompt.text || "");
  const newestTake =
    prompt.takes.length > 0
      ? prompt.takes.reduce((best, t) => (t.take > best.take ? t : best), prompt.takes[0])
      : null;
  const versions = Array.isArray(prompt.versions) ? prompt.versions : [];
  const newestVersionFor = versions.length > 0 ? versions[versions.length - 1].for_take : 2;
  const textLocked = newestTake != null && newestTake.take >= newestVersionFor;
  const masterName =
    prompt.master_id != null
      ? masterById.get(prompt.master_id)?.name ?? prompt.master_id
      : null;
  const upload = uploadState || EMPTY_UPLOAD;
  const rejectedMsg = formatRejectedMessage(upload.rejected, "image");
  const hasFailed = upload.failedFiles.length > 0;

  const solvedTake = getSolvedTake(prompt);
  const waitingCount = prompt.takes.filter((t) => t.check_status === "waiting").length;
  const doneOrFailedCount = prompt.takes.filter(
    (t) => t.check_status === "done" || t.check_status === "failed",
  ).length;
  const needsCheckCount = prompt.takes.filter(
    (t) => t.check_status === "none" || t.check_status === "failed",
  ).length;
  const isChecking = waitingCount > 0 || rechecking;

  async function handleSave() {
    if (savingText || !textDirty) return;
    setSavingText(true);
    setSaveError("");
    setSavedNote(false);
    try {
      await onSaveText(prompt.id, textDraft);
      setSavedNote(true);
      window.setTimeout(() => setSavedNote(false), 1800);
    } catch (err) {
      setSaveError(err?.message || "Could not save prompt.");
    } finally {
      setSavingText(false);
    }
  }

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(textDraft);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      const el = document.createElement("textarea");
      el.value = textDraft;
      el.setAttribute("readonly", "");
      el.style.position = "absolute";
      el.style.left = "-9999px";
      document.body.appendChild(el);
      el.select();
      document.execCommand("copy");
      document.body.removeChild(el);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  }

  async function handleConfirmDelete() {
    if (deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await onDelete(prompt.id);
    } catch (err) {
      setDeleteError(err?.message || "Could not delete prompt.");
      setDeleting(false);
    }
  }

  return (
    <article
      aria-labelledby={`prompt-code-${prompt.id}`}
      className="rounded-xl border border-line bg-panel p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line/60 pb-4">
        <div className="flex flex-wrap items-center gap-3">
          <h2
            id={`prompt-code-${prompt.id}`}
            className="font-display text-[38px] leading-none tracking-[-0.01em] text-ivory"
          >
            {prompt.code}
          </h2>
          <span className="rounded-full border border-line bg-raised px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
            {prompt.mode === "batch" ? "Batch" : "Individual"}
          </span>
          {solvedTake ? (
            <span className="rounded-full border border-sage/50 bg-sage/10 px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-sage">
              Solved with take {solvedTake.take}
            </span>
          ) : null}
          {masterName ? (
            <span className="text-[12.5px] text-muted">Master: {masterName}</span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {prompt.takes.length > 0 ? (
            <button
              type="button"
              onClick={() => onOpenRecheck(prompt.id)}
              className="rounded-lg border border-line bg-panel px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:border-amber/60 hover:text-amber"
            >
              Compare takes
            </button>
          ) : null}

          {needsCheckCount > 0 || isChecking ? (
            <button
              type="button"
              disabled={isChecking}
              onClick={() => onRecheckAndOpen(prompt.id)}
              className="rounded-lg border border-amber/50 bg-amber/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-amber-soft transition hover:bg-amber hover:text-ink disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isChecking
                ? `Checking ${doneOrFailedCount} of ${prompt.takes.length}`
                : "Check again"}
            </button>
          ) : null}

          <button
            type="button"
            onClick={handleCopy}
            className="rounded-lg border border-line bg-raised px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:border-amber/60 hover:text-amber"
          >
            {copied ? "Copied" : "Copy"}
          </button>

          <label htmlFor={uploadInputId} className="sr-only">
            Upload new takes for {prompt.code}
          </label>
          <input
            ref={uploadInputRef}
            id={uploadInputId}
            type="file"
            multiple
            accept={IMAGE_ACCEPT}
            onChange={(event) => {
              onUploadTakes(prompt.id, event.target.files);
              event.target.value = "";
            }}
            className="sr-only"
          />
          <button
            type="button"
            onClick={() => uploadInputRef.current?.click()}
            className="rounded-lg bg-amber px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ink transition hover:bg-amber-soft"
          >
            Upload
          </button>

          {confirmingDelete ? (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={deleting}
                onClick={handleConfirmDelete}
                className="rounded-lg border border-ember bg-ember/20 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ember transition hover:bg-ember hover:text-ink disabled:opacity-50"
              >
                {deleting ? "Deleting..." : "Confirm delete"}
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => setConfirmingDelete(false)}
                className="rounded-lg border border-line px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted transition hover:text-ivory"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmingDelete(true)}
              className="rounded-lg border border-line px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted transition hover:border-ember/60 hover:text-ember"
            >
              Delete
            </button>
          )}
        </div>
      </div>

      {recheckError ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
        >
          {recheckError}
        </p>
      ) : null}

      {deleteError ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
        >
          {deleteError}
        </p>
      ) : null}

      <div className="mt-4 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor={textareaId}
            className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted"
          >
            Prompt text
          </label>
          <div className="flex items-center gap-2">
            {savedNote ? (
              <span className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-sage">
                Saved
              </span>
            ) : null}
            {!textLocked ? (
              <button
                type="button"
                disabled={!textDirty || savingText}
                onClick={handleSave}
                className="rounded-lg border border-line bg-raised px-3 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] text-ivory transition hover:border-amber/60 hover:text-amber disabled:cursor-not-allowed disabled:opacity-45"
              >
                {savingText ? "Saving..." : "Save"}
              </button>
            ) : null}
          </div>
        </div>
        <textarea
          id={textareaId}
          rows={5}
          readOnly={textLocked}
          value={textDraft}
          onChange={(event) => setTextDraft(event.target.value)}
          className={[
            "w-full resize-y rounded-lg border border-line bg-ink px-3.5 py-2.5 text-[13.5px] leading-relaxed text-ivory focus:border-amber/60 focus:outline-none",
            textLocked ? "cursor-default opacity-80" : "",
          ].join(" ")}
        />
        {textLocked ? (
          <p className="text-[12px] text-muted">
            This prompt already has its image. Make a new prompt for the next take.
          </p>
        ) : null}
        {saveError ? (
          <p role="alert" className="text-[12px] text-ember">
            {saveError}
          </p>
        ) : null}
      </div>

      {upload.active ? (
        <p aria-live="polite" className="mt-4 text-[12.5px] text-amber-soft">
          Uploading {upload.done} of {upload.total}
        </p>
      ) : null}

      {rejectedMsg ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
        >
          {rejectedMsg}
        </p>
      ) : null}

      {hasFailed ? (
        <div
          role="alert"
          className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
        >
          <span>
            {upload.failedFiles.length}{" "}
            {upload.failedFiles.length === 1 ? "file" : "files"} failed to upload. {upload.error}
          </span>
          <button
            type="button"
            disabled={upload.active}
            onClick={() => onRetryTakes(prompt.id)}
            className="shrink-0 rounded-md border border-ember/60 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:bg-ember/20 disabled:opacity-50"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="mt-5">
        <p className="mb-2.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
          Takes
        </p>
        <ul className="flex flex-wrap gap-3">
          {prompt.file_ids.map((fileId) => {
            const shot = shotsById.get(fileId);
            if (!shot) {
              return (
                <li
                  key={`orig-${fileId}`}
                  className="flex w-36 flex-col overflow-hidden rounded-lg border border-dashed border-line bg-ink"
                >
                  <div className="flex aspect-[4/3] w-full items-center justify-center px-2 text-center text-[12px] text-muted">
                    Shot removed
                  </div>
                  <div className="flex items-center justify-between gap-1 border-t border-line/60 px-2 py-1.5">
                    <span className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-muted">
                      take 1
                    </span>
                  </div>
                </li>
              );
            }
            return (
              <li
                key={`orig-${fileId}`}
                className="w-36 overflow-hidden rounded-lg border border-line bg-ink"
              >
                <div className="aspect-[4/3] w-full overflow-hidden bg-raised">
                  <img
                    src={shot.url}
                    alt={shot.name}
                    loading="lazy"
                    decoding="async"
                    className="h-full w-full object-cover"
                  />
                </div>
                <div className="px-2 py-1.5">
                  <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-muted">
                    take 1
                  </p>
                  <p title={shot.name} className="truncate text-[11px] text-ivory/90">
                    {shot.name}
                  </p>
                </div>
              </li>
            );
          })}

          {prompt.takes.map((take) => (
            <li
              key={take.id}
              className="w-36 overflow-hidden rounded-lg border border-amber/30 bg-ink"
            >
              <div className="aspect-[4/3] w-full overflow-hidden bg-raised">
                <img
                  src={take.url}
                  alt={take.name}
                  loading="lazy"
                  decoding="async"
                  className="h-full w-full object-cover"
                />
              </div>
              <div className="px-2 py-1.5">
                <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-amber-soft">
                  take {take.take}
                </p>
                <p title={take.name} className="truncate text-[11px] text-ivory/90">
                  {take.name}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </article>
  );
}

export default function QueryRedoView({
  session,
  prompts,
  redoStatus,
  redoError,
  takeUploads,
  recheckingIds,
  recheckErrors,
  onRetryLoad,
  onRename,
  onBackToCheck,
  onSavePromptText,
  onDeletePrompt,
  onUploadTakes,
  onRetryTakes,
  onRecheckAndOpen,
  onOpenRecheck,
}) {
  const [filter, setFilter] = useState("all");
  const shotsById = new Map(session.shots.map((s) => [s.id, s]));
  const masterById = new Map(session.masterShots.map((m) => [m.id, m]));

  const solvedCount = prompts.filter((p) => Boolean(getSolvedTake(p))).length;
  const openCount = prompts.length - solvedCount;
  const counts = {
    all: prompts.length,
    open: openCount,
    solved: solvedCount,
  };

  const visiblePrompts = prompts.filter((p) => {
    const solved = Boolean(getSolvedTake(p));
    if (filter === "open") return !solved;
    if (filter === "solved") return solved;
    return true;
  });

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />

        <button
          type="button"
          onClick={onBackToCheck}
          className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-line px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          <BackIcon />
          Back to check
        </button>
      </div>

      <div className="relative flex-1 overflow-y-auto px-8 py-6">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <h1 className="font-display text-[32px] leading-tight text-ivory">Redo prompts</h1>

            {prompts.length > 0 ? (
              <div
                className="flex flex-wrap items-center gap-2"
                role="tablist"
                aria-label="Filter redo prompts"
              >
                {REDO_FILTERS.map((opt) => {
                  const active = filter === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setFilter(opt.value)}
                      className={[
                        "rounded-full border px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] transition",
                        active
                          ? "border-amber/60 bg-amber/15 text-amber-soft"
                          : "border-line bg-panel text-muted hover:border-ivory/30 hover:text-ivory",
                      ].join(" ")}
                    >
                      {opt.label}{" "}
                      <span className={active ? "text-amber-soft/90" : "text-muted/70"}>
                        ({counts[opt.value]})
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : null}
          </div>

          {redoStatus === "loading" ? (
            <div className="rounded-xl border border-line bg-panel px-6 py-12 text-center">
              <p className="text-[14px] text-muted">Loading redo prompts...</p>
            </div>
          ) : redoStatus === "error" ? (
            <div
              role="alert"
              className="rounded-xl border border-ember/40 bg-ember/10 px-6 py-10 text-center"
            >
              <p className="font-display text-[24px] text-ember">Could not load redo prompts</p>
              <p className="mt-2 text-[13.5px] text-ember/90">{redoError}</p>
              <button
                type="button"
                onClick={onRetryLoad}
                className="mt-5 rounded-lg bg-amber px-5 py-2 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
              >
                Retry
              </button>
            </div>
          ) : prompts.length === 0 ? (
            <div className="rounded-xl border border-line bg-panel px-6 py-14 text-center">
              <p className="text-[15px] text-muted">No redo prompts yet</p>
              <button
                type="button"
                onClick={onBackToCheck}
                className="mt-5 rounded-lg border border-line bg-raised px-5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber"
              >
                Back to check
              </button>
            </div>
          ) : visiblePrompts.length === 0 ? (
            <div className="rounded-xl border border-line bg-panel px-6 py-10 text-center">
              <p className="text-[13.5px] text-muted">No redo prompts match this filter.</p>
            </div>
          ) : (
            <div className="flex flex-col gap-5">
              {visiblePrompts.map((prompt) => (
                <RedoPromptCard
                  key={prompt.id}
                  prompt={prompt}
                  shotsById={shotsById}
                  masterById={masterById}
                  uploadState={takeUploads[prompt.id]}
                  rechecking={Boolean(recheckingIds[prompt.id])}
                  recheckError={recheckErrors[prompt.id] || ""}
                  onSaveText={onSavePromptText}
                  onDelete={onDeletePrompt}
                  onUploadTakes={onUploadTakes}
                  onRetryTakes={onRetryTakes}
                  onRecheckAndOpen={onRecheckAndOpen}
                  onOpenRecheck={onOpenRecheck}
                />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
