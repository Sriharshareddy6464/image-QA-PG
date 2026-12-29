import { useId, useRef, useState } from "react";
import SessionTitleEditor from "./SessionTitleEditor";
import { formatRejectedMessage, IMAGE_ACCEPT } from "./fileValidation";

function CloseIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
    </svg>
  );
}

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

const SHEET_FILTERS = [
  { value: "all_new", label: "All new" },
  { value: "missing", label: "Missing" },
  { value: "linked", label: "Linked" },
];

export default function QueryFilesView({
  session,
  plan,
  planError,
  shotUpload,
  removeError,
  removingIds,
  startingRun,
  startRunError,
  onRename,
  onBackToSource,
  onAddShots,
  onRetryShots,
  onRemoveFile,
  onLinkShotFile,
  onStartCheck,
}) {
  const uploadInputId = useId();
  const chatInputId = useId();
  const uploadInputRef = useRef(null);

  const [dragging, setDragging] = useState(false);
  const [chatText, setChatText] = useState("");
  const [sheetFilter, setSheetFilter] = useState("all_new");
  const [expandedReuses, setExpandedReuses] = useState(() => new Set());

  const rejectedMsg = formatRejectedMessage(shotUpload.rejected, "image");
  const hasFailed = shotUpload.failedFiles.length > 0;
  const canStartCheck = session.shots.length > 0 && !startingRun;

  const planShots = Array.isArray(plan?.shots) ? plan.shots : [];
  const hasSheetShots = planShots.length > 0;
  const newPlanShots = planShots.filter((s) => s.reuse_of == null);
  const newShotNumbers = new Set(newPlanShots.map((s) => s.number));
  const reusedBySource = new Map();
  const orphanReuses = [];
  for (const shot of planShots) {
    if (shot.reuse_of == null) continue;
    if (newShotNumbers.has(shot.reuse_of)) {
      const bucket = reusedBySource.get(shot.reuse_of) || [];
      bucket.push(shot);
      reusedBySource.set(shot.reuse_of, bucket);
    } else {
      orphanReuses.push(shot);
    }
  }
  const fileById = new Map(session.shots.map((f) => [f.id, f]));
  const shotOwnerByFileId = new Map();
  for (const shot of newPlanShots) {
    if (shot.file_id) shotOwnerByFileId.set(shot.file_id, shot.number);
  }
  const linkedNewCount = newPlanShots.filter((s) => Boolean(s.file_id)).length;
  const missingNewCount = newPlanShots.length - linkedNewCount;
  const filterCounts = {
    all_new: newPlanShots.length,
    missing: missingNewCount,
    linked: linkedNewCount,
  };
  const visibleNewShots = newPlanShots.filter((shot) => {
    if (sheetFilter === "missing") return !shot.file_id;
    if (sheetFilter === "linked") return Boolean(shot.file_id);
    return true;
  });

  function toggleReuseFold(sourceNum) {
    setExpandedReuses((prev) => {
      const next = new Set(prev);
      if (next.has(sourceNum)) next.delete(sourceNum);
      else next.add(sourceNum);
      return next;
    });
  }

  function handleChatSubmit(event) {
    event.preventDefault();
    if (!canStartCheck) return;
    onStartCheck(chatText);
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setDragging(false);
        }
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        onAddShots(event.dataTransfer.files);
      }}
      className={[
        "flex min-h-0 flex-1 flex-col overflow-hidden transition-colors",
        dragging ? "bg-raised/40" : "",
      ].join(" ")}
    >
      {/* Top header with title, rename, and way back to source */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />

        <button
          type="button"
          onClick={onBackToSource}
          className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-line px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          <BackIcon />
          Back to source
        </button>
      </div>

      {/* Scrollable middle bands */}
      <div className="relative flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-8 py-6">
        {/* Top third: Files to check strip */}
        <section
          aria-labelledby="files-to-check-heading"
          className={[
            "flex min-h-[210px] shrink-0 flex-col rounded-xl border bg-panel p-5 transition",
            dragging ? "border-amber" : "border-line",
          ].join(" ")}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1
              id="files-to-check-heading"
              className="text-[14px] font-medium tracking-[0.02em] text-ivory"
            >
              Files to check
            </h1>

            {shotUpload.active ? (
              <p aria-live="polite" className="text-[12.5px] text-amber-soft">
                Uploading {shotUpload.done} of {shotUpload.total}
              </p>
            ) : null}
          </div>

          {removeError ? (
            <p
              role="alert"
              className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
            >
              {removeError}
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
                {shotUpload.failedFiles.length}{" "}
                {shotUpload.failedFiles.length === 1 ? "file" : "files"} failed to upload.{" "}
                {shotUpload.error}
              </span>
              <button
                type="button"
                disabled={shotUpload.active}
                onClick={onRetryShots}
                className="shrink-0 rounded-md border border-ember/60 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:bg-ember/20 disabled:opacity-50"
              >
                Retry
              </button>
            </div>
          ) : null}

          {session.shots.length > 0 ? (
            <ul className="mt-3 flex shrink-0 items-center gap-3 overflow-x-auto overflow-y-hidden pb-1.5">
              {session.shots.map((shot) => {
                const removing = removingIds.has(shot.id);
                return (
                  <li
                    key={shot.id}
                    className="relative w-32 shrink-0 overflow-hidden rounded-lg border border-line bg-ink"
                  >
                    <div className="aspect-[4/3] w-full overflow-hidden bg-raised">
                      {shot.url ? (
                        <img
                          src={shot.url}
                          alt={shot.name}
                          className="h-full w-full object-cover"
                        />
                      ) : null}
                    </div>
                    <p
                      title={shot.name}
                      className="truncate px-2 py-1.5 text-[11px] text-muted"
                    >
                      {shot.name}
                    </p>
                    <button
                      type="button"
                      disabled={removing}
                      onClick={() => onRemoveFile(shot.id)}
                      aria-label={`Remove ${shot.name}`}
                      className="absolute right-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-ink/90 text-ivory transition hover:border-ember hover:text-ember disabled:opacity-40"
                    >
                      <CloseIcon />
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="mt-4 flex flex-1 items-center justify-center rounded-lg border border-dashed border-line px-4 text-center">
              <p className="text-[13px] text-muted">
                No files added yet. Drop PNG, JPG, or WebP images (up to 25 MB each) here or use
                the upload button below.
              </p>
            </div>
          )}
        </section>

        {/* Middle: Compared with the source + upload button */}
        <section
          aria-labelledby="compared-source-heading"
          className="flex flex-1 flex-col items-center justify-center gap-5 px-4 text-center"
        >
          <div className="flex flex-col items-center gap-2">
            <h2
              id="compared-source-heading"
              className="font-display text-[32px] leading-tight text-ivory"
            >
              Compared with the source
            </h2>

            <div className="flex flex-wrap items-center justify-center gap-2">
              {session.masterShots.map((file) => (
                <span
                  key={file.id}
                  className="inline-flex items-center gap-2 rounded-full border border-line bg-panel px-2.5 py-1 text-[11.5px] text-muted"
                >
                  {file.url ? (
                    <img
                      src={file.url}
                      alt=""
                      className="h-4 w-4 rounded-sm object-cover"
                    />
                  ) : null}
                  <span className="max-w-[160px] truncate">{file.name}</span>
                </span>
              ))}
              {session.shotSheet ? (
                <span className="inline-flex items-center rounded-full border border-line bg-panel px-2.5 py-1 text-[11.5px] text-muted">
                  <span className="max-w-[200px] truncate">{session.shotSheet.name}</span>
                </span>
              ) : null}
            </div>
          </div>

          <div>
            <label htmlFor={uploadInputId} className="sr-only">
              Upload files to check
            </label>
            <input
              ref={uploadInputRef}
              id={uploadInputId}
              type="file"
              multiple
              accept={IMAGE_ACCEPT}
              onChange={(event) => {
                onAddShots(event.target.files);
                event.target.value = "";
              }}
              className="sr-only"
            />
            <button
              type="button"
              onClick={() => uploadInputRef.current?.click()}
              className="rounded-lg bg-amber px-6 py-3 text-[13.5px] font-semibold text-ink transition hover:bg-amber-soft"
            >
              Upload the files, no limit
            </button>
          </div>
        </section>

        {hasSheetShots ? (
          <section
            aria-labelledby="shots-from-sheet-heading"
            className="shrink-0 rounded-xl border border-line bg-panel p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2
                  id="shots-from-sheet-heading"
                  className="text-[15px] font-medium text-ivory"
                >
                  Shots from the sheet
                </h2>
                <p className="mt-0.5 text-[12px] text-muted">
                  {plan?.counts?.total ?? planShots.length} total: {newPlanShots.length} new,{" "}
                  {plan?.counts?.reuse ?? 0} reused, {linkedNewCount} linked, {missingNewCount}{" "}
                  missing
                </p>
              </div>

              <div
                className="flex flex-wrap items-center gap-2"
                role="tablist"
                aria-label="Filter sheet shots"
              >
                {SHEET_FILTERS.map((opt) => {
                  const active = sheetFilter === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setSheetFilter(opt.value)}
                      className={[
                        "rounded-full border px-3 py-1 font-mono text-[10px] uppercase tracking-[0.14em] transition",
                        active
                          ? "border-amber/60 bg-amber/15 text-amber-soft"
                          : "border-line bg-ink text-muted hover:border-ivory/30 hover:text-ivory",
                      ].join(" ")}
                    >
                      {opt.label} ({filterCounts[opt.value]})
                    </button>
                  );
                })}
              </div>
            </div>

            {planError ? (
              <p
                role="alert"
                className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
              >
                {planError}
              </p>
            ) : null}

            {visibleNewShots.length === 0 ? (
              <p className="mt-4 text-center text-[13px] text-muted">
                No shots match this filter.
              </p>
            ) : (
              <ul className="mt-4 flex flex-col gap-2.5">
                {visibleNewShots.map((shot) => {
                  const linkedFile = shot.file_id ? fileById.get(shot.file_id) : null;
                  const suggestedFile =
                    !linkedFile && shot.suggested_file_id
                      ? fileById.get(shot.suggested_file_id)
                      : null;
                  const reuses = reusedBySource.get(shot.number) || [];
                  const expanded = expandedReuses.has(shot.number);
                  const whoLabel = shot.is_insert
                    ? "Visual insert"
                    : shot.people?.length > 0
                      ? shot.people.join(", ")
                      : "No people listed";
                  return (
                    <li
                      key={shot.number}
                      className="rounded-lg border border-line bg-ink px-4 py-3"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="flex min-w-0 flex-1 items-start gap-3">
                          <div className="h-12 w-16 shrink-0 overflow-hidden rounded border border-line bg-raised">
                            {linkedFile?.url ? (
                              <img
                                src={linkedFile.url}
                                alt={linkedFile.name}
                                loading="lazy"
                                className="h-full w-full object-cover"
                              />
                            ) : (
                              <div className="flex h-full w-full items-center justify-center font-mono text-[9px] uppercase tracking-[0.08em] text-muted">
                                Missing
                              </div>
                            )}
                          </div>

                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-[11px] font-medium text-ivory">
                                Shot {shot.number}
                              </span>
                              {shot.scene != null ? (
                                <span className="font-mono text-[10px] text-muted">
                                  Scene {shot.scene}
                                </span>
                              ) : null}
                              <span className="text-[12.5px] text-ivory/90">{whoLabel}</span>
                              {!linkedFile ? (
                                <span className="rounded-full border border-line bg-raised px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted">
                                  Missing
                                </span>
                              ) : null}
                            </div>
                            {shot.line ? (
                              <p className="mt-1 line-clamp-2 text-[12px] text-muted">
                                {shot.line}
                              </p>
                            ) : null}

                            {suggestedFile ? (
                              <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px]">
                                <span className="text-amber-soft">
                                  Suggested: {suggestedFile.name}
                                </span>
                                <button
                                  type="button"
                                  onClick={() => onLinkShotFile(shot.number, suggestedFile.id)}
                                  className="rounded border border-amber/60 bg-amber/15 px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-amber-soft transition hover:bg-amber/25"
                                >
                                  Accept
                                </button>
                              </div>
                            ) : null}
                          </div>
                        </div>

                        <div className="shrink-0">
                          <label htmlFor={`plan-shot-${shot.number}`} className="sr-only">
                            Link image for Shot {shot.number}
                          </label>
                          <select
                            id={`plan-shot-${shot.number}`}
                            value={shot.file_id ?? ""}
                            onChange={(event) =>
                              onLinkShotFile(shot.number, event.target.value || null)
                            }
                            className="max-w-[230px] rounded-lg border border-line bg-raised px-2.5 py-1.5 text-[12px] text-ivory focus:border-amber/60 focus:outline-none"
                          >
                            <option value="">Missing (unlinked)</option>
                            {session.shots.map((file) => {
                              const owner = shotOwnerByFileId.get(file.id);
                              const usedElsewhere = owner != null && owner !== shot.number;
                              return (
                                <option
                                  key={file.id}
                                  value={file.id}
                                  disabled={usedElsewhere}
                                >
                                  {file.name}
                                  {usedElsewhere ? ` (Shot ${owner})` : ""}
                                </option>
                              );
                            })}
                          </select>
                        </div>
                      </div>

                      {reuses.length > 0 ? (
                        <div className="mt-2.5 border-t border-line/50 pt-2">
                          <button
                            type="button"
                            onClick={() => toggleReuseFold(shot.number)}
                            className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted transition hover:text-ivory"
                          >
                            {expanded ? "Hide" : "Show"} {reuses.length} reused{" "}
                            {reuses.length === 1 ? "shot" : "shots"}
                          </button>
                          {expanded ? (
                            <ul className="mt-2 space-y-1.5 border-l border-line pl-3">
                              {reuses.map((reuse) => (
                                <li
                                  key={reuse.number}
                                  className="flex flex-wrap items-baseline gap-2 text-[12px] text-muted"
                                >
                                  <span className="font-mono text-[10.5px] text-ivory/80">
                                    Shot {reuse.number}
                                  </span>
                                  {reuse.scene != null ? (
                                    <span>Scene {reuse.scene}</span>
                                  ) : null}
                                  <span>
                                    {reuse.is_insert
                                      ? "Visual insert"
                                      : reuse.people?.join(", ") || ""}
                                  </span>
                                  <span className="text-[11px] text-muted/80">
                                    (uses Shot {shot.number})
                                  </span>
                                  {reuse.line ? (
                                    <span className="w-full truncate text-[11.5px] text-muted/80">
                                      {reuse.line}
                                    </span>
                                  ) : null}
                                </li>
                              ))}
                            </ul>
                          ) : null}
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            )}

            {orphanReuses.length > 0 ? (
              <div className="mt-3 rounded-lg border border-amber/40 bg-amber/10 px-3 py-2 text-[12px] text-amber-soft">
                Reused shots referencing a missing or reused shot:{" "}
                {orphanReuses.map((s) => `Shot ${s.number} → #${s.reuse_of}`).join(", ")}
              </div>
            ) : null}
          </section>
        ) : null}
      </div>

      {/* Pinned bottom bar: always visible outside the scrolling area */}
      <section
        aria-label="Start check"
        className="shrink-0 border-t border-line/60 bg-ink/90 px-8 py-3.5"
      >
        <form onSubmit={handleChatSubmit} className="mx-auto flex max-w-3xl items-center gap-3">
          <label htmlFor={chatInputId} className="sr-only">
            Note for check
          </label>
          <input
            id={chatInputId}
            type="text"
            disabled={startingRun}
            value={chatText}
            onChange={(event) => {
              setChatText(event.target.value);
            }}
            placeholder="Type here"
            className="min-w-0 flex-1 rounded-xl border border-line bg-panel px-4 py-2.5 text-[14px] text-ivory placeholder:text-muted/70 focus:border-amber/60 focus:outline-none disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={!canStartCheck}
            className="shrink-0 rounded-xl border border-line bg-raised px-5 py-2.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
          >
            {startingRun ? "Starting..." : "Send"}
          </button>
        </form>
        {startRunError ? (
          <p role="alert" className="mx-auto mt-2 max-w-3xl text-center text-[12px] text-ember">
            {startRunError}
          </p>
        ) : null}
      </section>
    </div>
  );
}
