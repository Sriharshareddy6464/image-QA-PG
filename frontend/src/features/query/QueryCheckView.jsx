import { useId } from "react";
import SessionTitleEditor from "./SessionTitleEditor";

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

const VERDICT_META = {
  correct: {
    label: "Correct",
    block: "bg-sage",
    badge: "border-sage/50 bg-sage/10 text-sage",
    box: "border-sage",
    tag: "bg-sage text-ink",
  },
  wrong: {
    label: "Wrong",
    block: "bg-ember",
    badge: "border-ember/50 bg-ember/10 text-ember",
    box: "border-ember",
    tag: "bg-ember text-ink",
  },
  redo: {
    label: "Redo",
    block: "bg-amber",
    badge: "border-amber/50 bg-amber/10 text-amber",
    box: "border-amber",
    tag: "bg-amber text-ink",
  },
  none: {
    label: "Not judged yet",
    block: "bg-muted/35",
    badge: "border-line bg-raised text-muted",
    box: "border-amber",
    tag: "bg-amber text-ink",
  },
};

const RUN_STATUS_LABEL = {
  queued: "Queued",
  running: "Running",
  done: "Done",
  failed: "Failed",
};

function clamp01(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.min(1, Math.max(0, n));
}

function normalizeXYWHBox(box) {
  if (!Array.isArray(box) || box.length !== 4) return null;
  const [rawX, rawY, rawW, rawH] = box.map(Number);
  if ([rawX, rawY, rawW, rawH].some((v) => !Number.isFinite(v))) return null;
  const left = clamp01(rawX);
  const top = clamp01(rawY);
  const width = Math.min(1 - left, Math.max(0, rawW));
  const height = Math.min(1 - top, Math.max(0, rawH));
  if (width <= 0 || height <= 0) return null;
  return { left, top, width, height };
}

function verdictInfo(result) {
  if (result?.status === "failed") {
    return {
      label: "Failed",
      block: "bg-ember/70",
      badge: "border-ember/50 bg-ember/10 text-ember",
      box: "border-ember",
      tag: "bg-ember text-ink",
    };
  }
  if (result?.verdict === "correct") return VERDICT_META.correct;
  if (result?.verdict === "wrong") return VERDICT_META.wrong;
  if (result?.verdict === "redo") return VERDICT_META.redo;
  return VERDICT_META.none;
}

function formatDetectedText(result) {
  if (!result || result.status === "waiting") return "—";
  if (result.status === "failed") return "—";
  const detections = Array.isArray(result.detections) ? result.detections : [];
  if (detections.length === 0) return "None";
  return detections
    .map((d) => {
      const label = d?.label || "object";
      return typeof d?.score === "number"
        ? `${label} (${Math.round(d.score * 100)}%)`
        : label;
    })
    .join(", ");
}

function formatNotDetectedText(result) {
  if (!result || result.not_detected == null) return "—";
  if (!Array.isArray(result.not_detected) || result.not_detected.length === 0) {
    return "None";
  }
  return result.not_detected.join(", ");
}

function resolveMasterLabel(result, masterById) {
  if (!result || result.master_id == null) return "Not sorted yet";
  const master = masterById.get(result.master_id);
  return master ? master.name : result.master_id;
}

function ShotCard({ index, shot, result, masterLabel }) {
  const info = verdictInfo(result);
  const detections = Array.isArray(result?.detections) ? result.detections : [];
  const isWaiting = !result || result.status === "waiting";
  const isFailed = result?.status === "failed";
  const hasIntrinsicSize =
    typeof result?.width === "number" &&
    result.width > 0 &&
    typeof result?.height === "number" &&
    result.height > 0;

  return (
    <article
      id={`check-shot-${shot.id}`}
      className="scroll-mt-6 overflow-hidden rounded-xl border border-line bg-panel"
    >
      {/* Image area: inline-block wrapper shrinks to exact rendered image rect so boxes never land on empty space */}
      <div className="flex w-full items-center justify-center bg-ink p-4">
        <div className="relative inline-block max-w-full leading-none">
          <img
            src={shot.url}
            alt={`Shot ${index + 1}: ${shot.name}`}
            loading="lazy"
            decoding="async"
            style={
              hasIntrinsicSize
                ? { aspectRatio: `${result.width} / ${result.height}` }
                : undefined
            }
            className="block max-h-[62vh] w-auto max-w-full rounded-sm"
          />

          {!isFailed && detections.length > 0 ? (
            <div className="pointer-events-none absolute inset-0">
              {detections.map((det, detIdx) => {
                const box = normalizeXYWHBox(det?.box);
                if (!box) return null;
                const labelText =
                  typeof det?.score === "number"
                    ? `${det.label || "object"} ${Math.round(det.score * 100)}%`
                    : det?.label || "object";
                const placeInside = box.top < 0.08;
                const alignRight = box.left + box.width > 0.72;
                return (
                  <div
                    key={`${det.label ?? "det"}-${detIdx}`}
                    style={{
                      left: `${box.left * 100}%`,
                      top: `${box.top * 100}%`,
                      width: `${box.width * 100}%`,
                      height: `${box.height * 100}%`,
                    }}
                    className={["absolute border-2", info.box].join(" ")}
                  >
                    <span
                      className={[
                        "absolute whitespace-nowrap rounded-sm px-1.5 py-0.5 font-mono text-[10px] font-medium leading-none",
                        alignRight ? "right-[-2px]" : "left-[-2px]",
                        placeInside ? "top-0" : "bottom-full mb-0.5",
                        info.tag,
                      ].join(" ")}
                    >
                      {labelText}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>

      {/* Caption & results under each image */}
      <div className="flex flex-col gap-3 border-t border-line/70 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-3">
            <span className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-muted">
              Shot {index + 1}
            </span>
            <h3 className="truncate text-[14px] font-medium text-ivory">{shot.name}</h3>
          </div>

          <span
            className={[
              "shrink-0 rounded-full border px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em]",
              info.badge,
            ].join(" ")}
          >
            {isWaiting ? "Waiting" : info.label}
          </span>
        </div>

        {isFailed ? (
          <p
            role="alert"
            className="rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
          >
            {result?.error || "Could not check this shot."}
          </p>
        ) : (
          <dl className="grid gap-2 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                Detected
              </dt>
              <dd className="mt-0.5 text-ivory">{formatDetectedText(result)}</dd>
            </div>
            <div>
              <dt className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                Not detected
              </dt>
              <dd className="mt-0.5 text-ivory">{formatNotDetectedText(result)}</dd>
            </div>
          </dl>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/50 pt-2.5 text-[12px] text-muted">
          <span>Master: {masterLabel}</span>
          {result?.reason ? <span className="text-ivory/80">{result.reason}</span> : null}
        </div>
      </div>
    </article>
  );
}

export default function QueryCheckView({
  session,
  run,
  runStatus,
  runError,
  onRetryLoad,
  onRename,
  onBackToFiles,
}) {
  const chatInputId = useId();
  const masterById = new Map(session.masterShots.map((m) => [m.id, m]));
  const resultByFileId = new Map(
    (Array.isArray(run?.results) ? run.results : []).map((r) => [r.file_id, r]),
  );

  const orderedRows = session.shots.map((shot, index) => ({
    index,
    shot,
    result: resultByFileId.get(shot.id) ?? null,
    masterLabel: resolveMasterLabel(resultByFileId.get(shot.id) ?? null, masterById),
  }));

  const doneCount = typeof run?.done === "number" ? run.done : 0;
  const totalCount = typeof run?.total === "number" ? run.total : session.shots.length;
  const statusLabel = run?.status ? RUN_STATUS_LABEL[run.status] ?? run.status : "";

  function scrollToShot(shotId) {
    const el = document.getElementById(`check-shot-${shotId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Top header with title, rename, and way back to files */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />

        <button
          type="button"
          onClick={onBackToFiles}
          className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-line px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          <BackIcon />
          Back to files
        </button>
      </div>

      {/* Scrollable main content */}
      <div className="flex-1 overflow-y-auto px-8 py-6">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-8">
          {runStatus === "loading" ? (
            <div className="rounded-xl border border-line bg-panel px-6 py-12 text-center">
              <p className="text-[14px] text-muted">Loading check...</p>
            </div>
          ) : runStatus === "none" ? (
            <div className="rounded-xl border border-line bg-panel px-6 py-12 text-center">
              <p className="font-display text-[26px] text-ivory">No check has been run yet</p>
              <p className="mt-2 text-[13.5px] text-muted">
                Go back to your files and press Send to start the check.
              </p>
              <button
                type="button"
                onClick={onBackToFiles}
                className="mt-5 rounded-lg bg-amber px-5 py-2.5 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
              >
                Back to files
              </button>
            </div>
          ) : runStatus === "error" && !run ? (
            <div
              role="alert"
              className="rounded-xl border border-ember/40 bg-ember/10 px-6 py-10 text-center"
            >
              <p className="font-display text-[24px] text-ember">Could not load check</p>
              <p className="mt-2 text-[13.5px] text-ember/90">{runError}</p>
              <button
                type="button"
                onClick={onRetryLoad}
                className="mt-5 rounded-lg bg-amber px-5 py-2 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
              >
                Retry
              </button>
            </div>
          ) : (
            <>
              {/* Progress row and thin block bar */}
              <section
                aria-label="Check progress"
                className="rounded-xl border border-line bg-panel px-5 py-4"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-3">
                  <div className="flex flex-wrap items-baseline gap-3">
                    <h1 className="text-[16px] font-medium text-ivory" aria-live="polite">
                      {doneCount} of {totalCount} checked
                    </h1>
                    {statusLabel ? (
                      <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                        {statusLabel}
                      </span>
                    ) : null}
                  </div>

                  {run?.note ? (
                    <p className="max-w-md truncate text-[12.5px] text-muted">
                      Note: {run.note}
                    </p>
                  ) : null}
                </div>

                {run?.status === "failed" && run?.error ? (
                  <p
                    role="alert"
                    className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
                  >
                    {run.error}
                  </p>
                ) : null}

                {runError ? (
                  <p
                    role="alert"
                    className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
                  >
                    {runError}
                  </p>
                ) : null}

                {/* Thin block bar, one per shot */}
                {orderedRows.length > 0 ? (
                  <div
                    className="mt-3 flex w-full items-center gap-1"
                    role="list"
                    aria-label="Shot status bar"
                  >
                    {orderedRows.map(({ index, shot, result }) => {
                      const info = verdictInfo(result);
                      const label = `Shot ${index + 1}: ${
                        result?.status === "waiting" || !result ? "Not judged yet" : info.label
                      }`;
                      return (
                        <button
                          key={shot.id}
                          type="button"
                          role="listitem"
                          onClick={() => scrollToShot(shot.id)}
                          title={label}
                          aria-label={label}
                          className={[
                            "h-5 min-w-[4px] flex-1 rounded-[2px] transition hover:opacity-80",
                            info.block,
                          ].join(" ")}
                        />
                      );
                    })}
                  </div>
                ) : null}

                <div className="mt-2.5 flex flex-wrap items-center gap-4 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-[2px] bg-sage" />
                    Correct
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-[2px] bg-ember" />
                    Wrong
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-[2px] bg-amber" />
                    Redo
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-[2px] bg-muted/35" />
                    Not judged yet
                  </span>
                </div>
              </section>

              {/* Middle: Shots as large images with detection boxes */}
              <section aria-label="Checked shots" className="flex flex-col gap-6">
                {orderedRows.map(({ index, shot, result, masterLabel }) => (
                  <ShotCard
                    key={shot.id}
                    index={index}
                    shot={shot}
                    result={result}
                    masterLabel={masterLabel}
                  />
                ))}
              </section>

              {/* Below: Summary table */}
              <section
                aria-labelledby="check-table-heading"
                className="overflow-hidden rounded-xl border border-line bg-panel"
              >
                <div className="border-b border-line/70 px-5 py-3.5">
                  <h2 id="check-table-heading" className="text-[14px] font-medium text-ivory">
                    Results table
                  </h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-[13px]">
                    <thead>
                      <tr className="border-b border-line/70 font-mono text-[9.5px] uppercase tracking-[0.16em] text-muted">
                        <th scope="col" className="px-5 py-3 font-medium">
                          Shot
                        </th>
                        <th scope="col" className="px-5 py-3 font-medium">
                          Master
                        </th>
                        <th scope="col" className="px-5 py-3 font-medium">
                          Detected
                        </th>
                        <th scope="col" className="px-5 py-3 font-medium">
                          Not detected
                        </th>
                        <th scope="col" className="px-5 py-3 font-medium">
                          Result
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line/50">
                      {orderedRows.map(({ index, shot, result, masterLabel }) => {
                        const info = verdictInfo(result);
                        const isWaiting = !result || result.status === "waiting";
                        return (
                          <tr
                            key={shot.id}
                            onClick={() => scrollToShot(shot.id)}
                            className="cursor-pointer transition hover:bg-raised/60"
                          >
                            <td className="whitespace-nowrap px-5 py-3 text-ivory">
                              <span className="mr-2 font-mono text-[10px] text-muted">
                                {index + 1}
                              </span>
                              {shot.name}
                            </td>
                            <td className="whitespace-nowrap px-5 py-3 text-muted">
                              {masterLabel}
                            </td>
                            <td className="px-5 py-3 text-ivory">
                              {formatDetectedText(result)}
                            </td>
                            <td className="px-5 py-3 text-ivory">
                              {formatNotDetectedText(result)}
                            </td>
                            <td className="whitespace-nowrap px-5 py-3">
                              <span
                                className={[
                                  "inline-flex rounded-full border px-2.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em]",
                                  info.badge,
                                ].join(" ")}
                              >
                                {isWaiting ? "Waiting" : info.label}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}
        </div>
      </div>

      {/* Bottom: Disabled chat input */}
      <div className="shrink-0 border-t border-line/60 bg-ink/80 px-8 py-4">
        <div className="mx-auto flex max-w-3xl flex-col gap-1.5">
          <div className="flex items-center gap-3">
            <label htmlFor={chatInputId} className="sr-only">
              Ask again
            </label>
            <input
              id={chatInputId}
              type="text"
              disabled
              placeholder="Type here"
              className="min-w-0 flex-1 rounded-xl border border-line bg-panel px-4 py-3 text-[14px] text-muted placeholder:text-muted/60 disabled:cursor-not-allowed disabled:opacity-60"
            />
            <button
              type="button"
              disabled
              className="shrink-0 rounded-xl border border-line bg-raised px-5 py-3 font-mono text-[10px] uppercase tracking-[0.16em] text-muted disabled:cursor-not-allowed disabled:opacity-60"
            >
              Send
            </button>
          </div>
          <p className="text-center text-[12px] text-muted">Ask again comes next</p>
        </div>
      </div>
    </div>
  );
}
