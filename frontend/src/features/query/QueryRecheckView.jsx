import { useId, useRef, useState } from "react";
import SessionTitleEditor from "./SessionTitleEditor";
import { formatRejectedMessage, IMAGE_ACCEPT } from "./fileValidation";
import {
  DetectionBoxImage,
  formatDetectedText,
  getPromptTextForTake,
  getSolvedTake,
  ReasonEditor,
  resolveMasterDisplay,
  VerdictButtons,
  verdictInfo,
} from "./shotDisplay";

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

const EMPTY_UPLOAD = {
  active: false,
  done: 0,
  total: 0,
  failedFiles: [],
  error: "",
  rejected: [],
};

const TAKE_CHECK_BADGE = {
  none: "Not checked",
  waiting: "Checking",
  failed: "Failed",
};

export default function QueryRecheckView({
  session,
  run,
  prompt,
  redoStatus,
  redoError,
  uploadState,
  rechecking,
  recheckError,
  takeErrors,
  creatingNext,
  nextError,
  onRetryLoad,
  onRename,
  onBackToRedo,
  onRecheck,
  onUpdateTake,
  onCreateNext,
  onUploadTakes,
  onRetryTakes,
}) {
  const instructionInputId = useId();
  const uploadInputId = useId();
  const uploadInputRef = useRef(null);

  const [instruction, setInstruction] = useState("");
  const [copiedNew, setCopiedNew] = useState(false);

  const shotsById = new Map(session.shots.map((s) => [s.id, s]));
  const masterById = new Map(session.masterShots.map((m) => [m.id, m]));
  const resultByFileId = new Map(
    (Array.isArray(run?.results) ? run.results : []).map((r) => [r.file_id, r]),
  );

  const upload = uploadState || EMPTY_UPLOAD;
  const rejectedMsg = formatRejectedMessage(upload.rejected, "image");
  const hasFailedUpload = upload.failedFiles.length > 0;

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const el = document.createElement("textarea");
      el.value = text;
      el.setAttribute("readonly", "");
      el.style.position = "absolute";
      el.style.left = "-9999px";
      document.body.appendChild(el);
      el.select();
      document.execCommand("copy");
      document.body.removeChild(el);
    }
    setCopiedNew(true);
    window.setTimeout(() => setCopiedNew(false), 1500);
  }

  let body = null;

  if (redoStatus === "loading") {
    body = (
      <div className="rounded-xl border border-line bg-panel px-6 py-12 text-center">
        <p className="text-[14px] text-muted">Loading recheck...</p>
      </div>
    );
  } else if (redoStatus === "error") {
    body = (
      <div
        role="alert"
        className="rounded-xl border border-ember/40 bg-ember/10 px-6 py-10 text-center"
      >
        <p className="font-display text-[24px] text-ember">Could not load recheck</p>
        <p className="mt-2 text-[13.5px] text-ember/90">{redoError}</p>
        <button
          type="button"
          onClick={onRetryLoad}
          className="mt-5 rounded-lg bg-amber px-5 py-2 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
        >
          Retry
        </button>
      </div>
    );
  } else if (!prompt) {
    body = (
      <div className="rounded-xl border border-line bg-panel px-6 py-12 text-center">
        <p className="font-display text-[26px] text-ivory">Redo prompt not found</p>
        <button
          type="button"
          onClick={onBackToRedo}
          className="mt-5 rounded-lg border border-line bg-raised px-5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber"
        >
          Back to redo prompts
        </button>
      </div>
    );
  } else {
    const solvedTake = getSolvedTake(prompt);
    const waitingCount = prompt.takes.filter((t) => t.check_status === "waiting").length;
    const doneOrFailedCount = prompt.takes.filter(
      (t) => t.check_status === "done" || t.check_status === "failed",
    ).length;
    const needsCheckCount = prompt.takes.filter(
      (t) => t.check_status === "none" || t.check_status === "failed",
    ).length;
    const isChecking = waitingCount > 0 || rechecking;

    const newestTake =
      prompt.takes.length > 0
        ? [...prompt.takes].sort((a, b) => b.take - a.take)[0]
        : null;
    const versions = Array.isArray(prompt.versions) ? prompt.versions : [];
    const newestVersion = versions.length > 0 ? versions[versions.length - 1] : null;
    const hasPendingVersion =
      newestVersion != null &&
      (newestTake == null || newestVersion.for_take > newestTake.take);

    const canShowNextButton =
      newestTake != null &&
      !hasPendingVersion &&
      (newestTake.verdict === "wrong" || newestTake.verdict === "redo");
    const nextTakeNumber = newestTake ? newestTake.take + 1 : 2;

    const masterName =
      prompt.master_id != null
        ? masterById.get(prompt.master_id)?.name ?? prompt.master_id
        : null;

    body = (
      <div className="flex flex-col gap-6">
        {/* Large prompt code header */}
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-line bg-panel px-6 py-5">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-[44px] leading-none tracking-[-0.01em] text-ivory">
              {prompt.code}
            </h1>
            <span className="rounded-full border border-line bg-raised px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
              {prompt.mode === "batch" ? "Batch" : "Individual"}
            </span>
            {solvedTake ? (
              <span className="rounded-full border border-sage/50 bg-sage/10 px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-sage">
                Solved with take {solvedTake.take}
              </span>
            ) : null}
            {masterName ? (
              <span className="text-[13px] text-muted">Master: {masterName}</span>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {isChecking ? (
              <span aria-live="polite" className="text-[13px] text-amber-soft">
                Checking {doneOrFailedCount} of {prompt.takes.length}
              </span>
            ) : null}

            {needsCheckCount > 0 || isChecking ? (
              <button
                type="button"
                disabled={isChecking}
                onClick={onRecheck}
                className="rounded-lg border border-amber/50 bg-amber/10 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-amber-soft transition hover:bg-amber hover:text-ink disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isChecking ? "Checking..." : "Check again"}
              </button>
            ) : null}
          </div>
        </section>

        {recheckError ? (
          <p
            role="alert"
            className="rounded-lg border border-ember/40 bg-ember/10 px-4 py-2.5 text-[12.5px] text-ember"
          >
            {recheckError}
          </p>
        ) : null}

        {/* Side-by-side comparison strip: take 1 first, then take 2, take 3... */}
        <section aria-label="Takes side by side">
          <div className="flex gap-5 overflow-x-auto pb-3">
            {/* Take 1 (original shot(s)) */}
            {prompt.file_ids.map((fileId) => {
              const shot = shotsById.get(fileId);
              const origResult = resultByFileId.get(fileId) ?? null;
              const origMasterInfo = resolveMasterDisplay(origResult, masterById);

              if (!shot) {
                return (
                  <article
                    key={`orig-${fileId}`}
                    className="flex w-[360px] shrink-0 flex-col overflow-hidden rounded-xl border border-dashed border-line bg-panel"
                  >
                    <div className="flex h-64 items-center justify-center bg-ink text-[13px] text-muted">
                      Shot removed
                    </div>
                    <div className="border-t border-line/60 px-5 py-4">
                      <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                        Take 1
                      </span>
                    </div>
                  </article>
                );
              }

              return (
                <article
                  key={`orig-${fileId}`}
                  className="flex w-[360px] shrink-0 flex-col overflow-hidden rounded-xl border border-line bg-panel"
                >
                  <DetectionBoxImage
                    src={shot.url}
                    alt={`Take 1: ${shot.name}`}
                    width={origResult?.width}
                    height={origResult?.height}
                    detections={origResult?.detections}
                    item={origResult}
                    maxHeightClass="max-h-[42vh]"
                  />

                  <div className="flex flex-1 flex-col gap-3 border-t border-line/70 px-5 py-4">
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                          Take 1 · Original
                        </span>
                        <h2 className="truncate text-[13.5px] font-medium text-ivory">
                          {shot.name}
                        </h2>
                      </div>
                      <span
                        className={[
                          "shrink-0 rounded-full border px-2.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em]",
                          verdictInfo(origResult).badge,
                        ].join(" ")}
                      >
                        {verdictInfo(origResult).label}
                      </span>
                    </div>

                    <div className="text-[12.5px]">
                      <span className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                        Detected:{" "}
                      </span>
                      <span className="text-ivory">{formatDetectedText(origResult)}</span>
                    </div>

                    <div className="text-[12.5px]">
                      <span className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                        Master:{" "}
                      </span>
                      <span className={origMasterInfo.needsPicker ? "text-amber-soft" : "text-ivory"}>
                        {origMasterInfo.text}
                      </span>
                      {origMasterInfo.sortNote ? (
                        <p className="mt-0.5 text-[11.5px] text-muted">{origMasterInfo.sortNote}</p>
                      ) : null}
                    </div>

                    {origResult?.reason ? (
                      <p className="mt-auto border-t border-line/50 pt-2.5 text-[12px] text-muted">
                        Original reason: {origResult.reason}
                      </p>
                    ) : null}
                  </div>
                </article>
              );
            })}

            {/* Uploaded takes: take 2, take 3, ... */}
            {prompt.takes.map((take) => {
              const info = verdictInfo(take);
              const masterInfo = resolveMasterDisplay(take, masterById);
              const takePromptText = getPromptTextForTake(prompt, take.take);
              const badgeText =
                take.verdict != null
                  ? info.label
                  : TAKE_CHECK_BADGE[take.check_status] ?? info.label;
              const isWaiting = take.check_status === "waiting";
              const isFailed = take.check_status === "failed";

              return (
                <article
                  key={take.id}
                  id={`recheck-take-${take.take}`}
                  className="flex w-[360px] shrink-0 flex-col overflow-hidden rounded-xl border border-amber/30 bg-panel"
                >
                  <DetectionBoxImage
                    src={take.url}
                    alt={`Take ${take.take}: ${take.name}`}
                    width={take.width}
                    height={take.height}
                    detections={take.detections}
                    item={take}
                    maxHeightClass="max-h-[42vh]"
                  />

                  <div className="flex flex-1 flex-col gap-3 border-t border-line/70 px-5 py-4">
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-amber-soft">
                          Take {take.take}
                        </span>
                        <h2 className="truncate text-[13.5px] font-medium text-ivory">
                          {take.name}
                        </h2>
                      </div>
                      <span
                        className={[
                          "shrink-0 rounded-full border px-2.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em]",
                          info.badge,
                        ].join(" ")}
                      >
                        {badgeText}
                      </span>
                    </div>

                    {isFailed ? (
                      <p
                        role="alert"
                        className="rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12px] text-ember"
                      >
                        {take.error || "Could not check this take."}
                      </p>
                    ) : (
                      <div className="text-[12.5px]">
                        <span className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                          Detected:{" "}
                        </span>
                        <span className="text-ivory">{formatDetectedText(take)}</span>
                      </div>
                    )}

                    <div className="text-[12.5px]">
                      <span className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                        Master:{" "}
                      </span>
                      <span className={masterInfo.needsPicker ? "text-amber-soft" : "text-ivory"}>
                        {masterInfo.text}
                      </span>
                      {masterInfo.sortNote ? (
                        <p className="mt-0.5 text-[11.5px] text-muted">{masterInfo.sortNote}</p>
                      ) : null}
                    </div>

                    <VerdictButtons
                      value={take.verdict ?? null}
                      ariaLabel={`Judge Take ${take.take}`}
                      disabled={isWaiting}
                      onSelect={(nextVerdict) =>
                        onUpdateTake(take.id, { verdict: nextVerdict })
                      }
                    />

                    <ReasonEditor
                      serverReason={take.reason}
                      placeholder={`Note for take ${take.take}`}
                      disabled={isWaiting}
                      onSave={(nextReason) =>
                        onUpdateTake(take.id, { reason: nextReason })
                      }
                    />

                    {takeErrors[take.id] ? (
                      <p role="alert" className="text-[12px] text-ember">
                        {takeErrors[take.id]}
                      </p>
                    ) : null}

                    {/* Prompt text used for this take */}
                    <div className="mt-auto border-t border-line/50 pt-3">
                      <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted">
                        Prompt for take {take.take}
                      </p>
                      <pre className="mt-1 whitespace-pre-wrap break-words font-sans text-[12px] leading-relaxed text-ivory/80">
                        {takePromptText}
                      </pre>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </section>

        {/* New prompt button when newest take is wrong or redo */}
        {canShowNextButton ? (
          <section className="rounded-xl border border-line bg-panel px-6 py-5">
            <form
              onSubmit={async (event) => {
                event.preventDefault();
                const ok = await onCreateNext(instruction);
                if (ok) setInstruction("");
              }}
              className="flex flex-wrap items-center gap-3"
            >
              <label htmlFor={instructionInputId} className="sr-only">
                Optional instruction for take {nextTakeNumber}
              </label>
              <input
                id={instructionInputId}
                type="text"
                value={instruction}
                onChange={(event) => setInstruction(event.target.value)}
                placeholder="Optional note for the next prompt"
                className="min-w-[220px] flex-1 rounded-lg border border-line bg-ink px-3.5 py-2.5 text-[13.5px] text-ivory placeholder:text-muted/60 focus:border-amber/60 focus:outline-none"
              />
              <button
                type="submit"
                disabled={creatingNext}
                className="shrink-0 rounded-lg bg-amber px-5 py-2.5 text-[13px] font-semibold text-ink transition hover:bg-amber-soft disabled:opacity-60"
              >
                {creatingNext ? "Creating..." : `New prompt: take ${nextTakeNumber}`}
              </button>
            </form>
            {nextError ? (
              <p role="alert" className="mt-2.5 text-[12.5px] text-ember">
                {nextError}
              </p>
            ) : null}
          </section>
        ) : null}

        {/* New pending prompt version waiting for its uploaded image */}
        {hasPendingVersion && newestVersion ? (
          <section className="rounded-xl border border-amber/40 bg-panel px-6 py-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-[26px] leading-tight text-ivory">
                Prompt for take {newestVersion.for_take}
              </h2>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => copyText(newestVersion.text)}
                  className="rounded-lg border border-line bg-raised px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:border-amber/60 hover:text-amber"
                >
                  {copiedNew ? "Copied" : "Copy"}
                </button>

                <label htmlFor={uploadInputId} className="sr-only">
                  Upload image for take {newestVersion.for_take}
                </label>
                <input
                  ref={uploadInputRef}
                  id={uploadInputId}
                  type="file"
                  multiple
                  accept={IMAGE_ACCEPT}
                  onChange={(event) => {
                    onUploadTakes(event.target.files);
                    event.target.value = "";
                  }}
                  className="sr-only"
                />
                <button
                  type="button"
                  onClick={() => uploadInputRef.current?.click()}
                  className="rounded-lg bg-amber px-4 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ink transition hover:bg-amber-soft"
                >
                  Upload take {newestVersion.for_take}
                </button>
              </div>
            </div>

            <pre className="mt-3 whitespace-pre-wrap break-words rounded-lg border border-line bg-ink px-4 py-3 font-sans text-[13.5px] leading-relaxed text-ivory">
              {newestVersion.text}
            </pre>

            {upload.active ? (
              <p aria-live="polite" className="mt-3 text-[12.5px] text-amber-soft">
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

            {hasFailedUpload ? (
              <div
                role="alert"
                className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
              >
                <span>
                  {upload.failedFiles.length}{" "}
                  {upload.failedFiles.length === 1 ? "file" : "files"} failed to upload.{" "}
                  {upload.error}
                </span>
                <button
                  type="button"
                  disabled={upload.active}
                  onClick={onRetryTakes}
                  className="shrink-0 rounded-md border border-ember/60 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:bg-ember/20 disabled:opacity-50"
                >
                  Retry
                </button>
              </div>
            ) : null}
          </section>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />

        <button
          type="button"
          onClick={onBackToRedo}
          className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-line px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          <BackIcon />
          Back to redo prompts
        </button>
      </div>

      <div className="relative flex-1 overflow-y-auto px-8 py-6">
        <div className="mx-auto w-full max-w-6xl pb-8">{body}</div>
      </div>
    </div>
  );
}
