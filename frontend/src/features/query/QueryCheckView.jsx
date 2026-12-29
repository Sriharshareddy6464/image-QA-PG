import { useId, useState } from "react";
import SessionTitleEditor from "./SessionTitleEditor";
import {
  DetectionBoxImage,
  formatDetectedText,
  formatNotDetectedText,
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

const FILTERS = [
  { value: "all", label: "All" },
  { value: "unjudged", label: "Not judged" },
  { value: "correct", label: "Correct" },
  { value: "wrong", label: "Wrong" },
  { value: "redo", label: "Redo" },
];

const RUN_STATUS_LABEL = {
  queued: "Queued",
  running: "Running",
  done: "Done",
  failed: "Failed",
};

function matchesFilter(result, filter) {
  if (filter === "all") return true;
  const verdict = result?.verdict ?? null;
  if (filter === "unjudged") return verdict === null;
  return verdict === filter;
}

function formatSheetShotTitle(planShot) {
  const parts = [`Shot ${planShot.number}`];
  if (planShot.scene != null) parts.push(`Scene ${planShot.scene}`);
  if (planShot.is_insert) {
    parts.push("Visual insert");
  } else if (Array.isArray(planShot.people) && planShot.people.length > 0) {
    parts.push(planShot.people.join(", "));
  }
  return parts.join(", ");
}

function formatPeopleHint(result) {
  const expectedCount = result?.expected?.count;
  const found = result?.people_found;
  if (expectedCount == null || found == null) return null;
  const unit = expectedCount === 1 ? "person" : "people";
  return `Expected ${expectedCount} ${unit}, found ${found}`;
}

function ShotCard({
  shot,
  shortLabel,
  fullLabel,
  result,
  masterInfo,
  masterShots,
  masterById,
  canEdit,
  ticked,
  onToggleTick,
  saveError,
  onUpdateResult,
}) {
  const masterSelectId = useId();
  const tickId = useId();

  const info = verdictInfo(result);
  const isWaiting = !result || result.status === "waiting";
  const isFailed = result?.status === "failed";
  const peopleHint = formatPeopleHint(result);
  const sorterHintName =
    result?.sorter_hint?.master_id != null
      ? masterById.get(result.sorter_hint.master_id)?.name ?? result.sorter_hint.master_id
      : null;

  return (
    <article
      id={`check-shot-${shot.id}`}
      className="scroll-mt-6 overflow-hidden rounded-xl border border-line bg-panel"
    >
      <DetectionBoxImage
        src={shot.url}
        alt={`${fullLabel}: ${shot.name}`}
        width={result?.width}
        height={result?.height}
        detections={result?.detections}
        item={result}
      />

      {/* Caption & results under each image */}
      <div className="flex flex-col gap-3 border-t border-line/70 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-3">
            <label
              htmlFor={tickId}
              className="inline-flex shrink-0 cursor-pointer items-center gap-2"
            >
              <input
                id={tickId}
                type="checkbox"
                checked={ticked}
                onChange={() => onToggleTick(shot.id)}
                aria-label={`Select ${shortLabel} for redo`}
                className="h-4 w-4 cursor-pointer rounded border-line bg-ink accent-[#E9A13B]"
              />
              <span className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-muted">
                {fullLabel}
              </span>
            </label>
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

        {peopleHint ? (
          <p className="text-[12.5px] text-muted">{peopleHint}</p>
        ) : null}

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

        {/* Sorting & master selector */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line/50 pt-3 text-[12.5px]">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
              Master
            </span>
            <span className={masterInfo.needsPicker ? "text-amber-soft" : "text-ivory"}>
              {masterInfo.text}
            </span>
            {sorterHintName ? (
              <span className="text-[12px] text-muted">
                (Sorter suggests: {sorterHintName})
              </span>
            ) : null}
            {masterInfo.sortNote ? (
              <span className="text-[12px] text-muted">{masterInfo.sortNote}</span>
            ) : null}

            {canEdit && masterShots.length > 0 && masterInfo.needsPicker ? (
              <>
                <label htmlFor={masterSelectId} className="sr-only">
                  Choose master for {shortLabel}
                </label>
                <select
                  id={masterSelectId}
                  value={result?.master_id ?? ""}
                  onChange={(event) => {
                    const value = event.target.value;
                    onUpdateResult(shot.id, { master_id: value || null });
                  }}
                  className="rounded-lg border border-line bg-raised px-2.5 py-1 text-[12px] text-ivory focus:border-amber/60 focus:outline-none"
                >
                  <option value="">Pick a master...</option>
                  {masterShots.map((master) => (
                    <option key={master.id} value={master.id}>
                      {master.name}
                    </option>
                  ))}
                </select>
              </>
            ) : null}
          </div>

          {canEdit ? (
            <VerdictButtons
              value={result?.verdict ?? null}
              ariaLabel={`Judge ${shortLabel}`}
              onSelect={(nextVerdict) =>
                onUpdateResult(shot.id, { verdict: nextVerdict })
              }
            />
          ) : null}
        </div>

        {/* Short reason field when run is done/failed */}
        {canEdit ? (
          <ReasonEditor
            serverReason={result?.reason}
            onSave={(nextReason) => onUpdateResult(shot.id, { reason: nextReason })}
          />
        ) : result?.reason ? (
          <p className="text-[12.5px] text-ivory/80">{result.reason}</p>
        ) : null}

        {saveError ? (
          <p
            role="alert"
            className="rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12px] text-ember"
          >
            {saveError}
          </p>
        ) : null}
      </div>
    </article>
  );
}

export default function QueryCheckView({
  session,
  plan,
  run,
  runStatus,
  runError,
  resultErrors,
  redoPromptCount,
  creatingRedo,
  createRedoError,
  startingRun,
  startRunError,
  onRetryLoad,
  onRename,
  onBackToFiles,
  onOpenRedo,
  onCheckAgain,
  onUpdateResult,
  onCreateRedoPrompts,
}) {
  const instructionInputId = useId();
  const [filter, setFilter] = useState("all");
  const [tickedIds, setTickedIds] = useState(() => new Set());
  const [redoMode, setRedoMode] = useState("individual");
  const [instruction, setInstruction] = useState("");

  const masterById = new Map(session.masterShots.map((m) => [m.id, m]));
  const resultByFileId = new Map(
    (Array.isArray(run?.results) ? run.results : []).map((r) => [r.file_id, r]),
  );

  const shotById = new Map(session.shots.map((s) => [s.id, s]));
  const hasSheetPlan = Array.isArray(plan?.shots) && plan.shots.length > 0;
  const planNewShots = hasSheetPlan
    ? plan.shots.filter((ps) => ps.reuse_of == null && ps.file_id && shotById.has(ps.file_id))
    : [];
  const linkedFileIds = new Set(planNewShots.map((ps) => ps.file_id));

  const orderedRows = hasSheetPlan
    ? [
        ...planNewShots.map((planShot, idx) => {
          const shot = shotById.get(planShot.file_id);
          const result = resultByFileId.get(shot.id) ?? null;
          return {
            index: idx,
            shot,
            planShot,
            shortLabel: `Shot ${planShot.number}`,
            fullLabel: formatSheetShotTitle(planShot),
            inSheet: true,
            result,
            masterInfo: resolveMasterDisplay(result, masterById),
          };
        }),
        ...session.shots
          .filter((shot) => !linkedFileIds.has(shot.id))
          .map((shot, idx) => {
            const result = resultByFileId.get(shot.id) ?? null;
            const extraLabel = `Extra ${idx + 1}`;
            return {
              index: planNewShots.length + idx,
              shot,
              planShot: null,
              shortLabel: extraLabel,
              fullLabel: extraLabel,
              inSheet: false,
              result,
              masterInfo: resolveMasterDisplay(result, masterById),
            };
          }),
      ]
    : session.shots.map((shot, index) => {
        const result = resultByFileId.get(shot.id) ?? null;
        const label = `Shot ${index + 1}`;
        return {
          index,
          shot,
          planShot: null,
          shortLabel: label,
          fullLabel: label,
          inSheet: true,
          result,
          masterInfo: resolveMasterDisplay(result, masterById),
        };
      });

  const counts = {
    all: orderedRows.length,
    unjudged: orderedRows.filter((row) => (row.result?.verdict ?? null) === null).length,
    correct: orderedRows.filter((row) => row.result?.verdict === "correct").length,
    wrong: orderedRows.filter((row) => row.result?.verdict === "wrong").length,
    redo: orderedRows.filter((row) => row.result?.verdict === "redo").length,
  };

  const visibleRows = orderedRows.filter((row) => matchesFilter(row.result, filter));

  const doneCount = typeof run?.done === "number" ? run.done : 0;
  const totalCount = typeof run?.total === "number" ? run.total : session.shots.length;
  const statusLabel = run?.status ? RUN_STATUS_LABEL[run.status] ?? run.status : "";
  const isRunActive = run?.status === "queued" || run?.status === "running";
  const canEdit = run?.status === "done" || run?.status === "failed";

  const validTickedIds = orderedRows
    .map((row) => row.shot.id)
    .filter((id) => tickedIds.has(id));

  let batchDisabledReason = "";
  if (validTickedIds.length < 2) {
    batchDisabledReason = "Batch needs 2 or more shots with the same master.";
  } else {
    const masterIds = validTickedIds.map((id) => resultByFileId.get(id)?.master_id ?? null);
    if (masterIds.some((mid) => mid === null)) {
      batchDisabledReason = "Batch needs every ticked shot assigned to a master.";
    } else if (new Set(masterIds).size > 1) {
      batchDisabledReason = "Batch needs all ticked shots to have the same master.";
    }
  }
  const batchEligible = batchDisabledReason === "";
  const effectiveMode = redoMode === "batch" && batchEligible ? "batch" : "individual";
  const canSendRedo =
    validTickedIds.length > 0 && !creatingRedo && (effectiveMode !== "batch" || batchEligible);

  function toggleTick(shotId) {
    setTickedIds((prev) => {
      const next = new Set(prev);
      if (next.has(shotId)) next.delete(shotId);
      else next.add(shotId);
      return next;
    });
  }

  function tickAllRedo() {
    const next = new Set();
    for (const row of orderedRows) {
      if (row.result?.verdict === "redo" || row.result?.verdict === "wrong") {
        next.add(row.shot.id);
      }
    }
    setTickedIds(next);
  }

  async function handleRedoSubmit(event) {
    event.preventDefault();
    if (!canSendRedo) return;
    const ok = await onCreateRedoPrompts({
      mode: effectiveMode,
      fileIds: validTickedIds,
      instruction,
    });
    if (ok) {
      setTickedIds(new Set());
      setInstruction("");
      setRedoMode("individual");
    }
  }

  function scrollToShot(shotId) {
    setFilter("all");
    requestAnimationFrame(() => {
      const el = document.getElementById(`check-shot-${shotId}`);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />

        <div className="flex shrink-0 flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={onOpenRedo}
            className="rounded-lg border border-line bg-panel px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber"
          >
            Redo prompts ({redoPromptCount})
          </button>

          <button
            type="button"
            disabled={isRunActive || startingRun || session.shots.length === 0}
            onClick={onCheckAgain}
            className="rounded-lg border border-line bg-raised px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
          >
            {startingRun ? "Starting..." : "Check again"}
          </button>

          <button
            type="button"
            onClick={onBackToFiles}
            className="inline-flex items-center gap-2 rounded-lg border border-line px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
          >
            <BackIcon />
            Back to files
          </button>
        </div>
      </div>

      <div className="relative flex-1 overflow-y-auto px-8 py-6">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 pb-8">
          {startRunError ? (
            <p
              role="alert"
              className="rounded-lg border border-ember/40 bg-ember/10 px-4 py-2.5 text-[12.5px] text-ember"
            >
              {startRunError}
            </p>
          ) : null}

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

                {orderedRows.length > 0 ? (
                  <div
                    className="mt-3 flex w-full items-center gap-1"
                    role="list"
                    aria-label="Shot status bar"
                  >
                    {orderedRows.map(({ shot, shortLabel, result }) => {
                      const info = verdictInfo(result);
                      const label = `${shortLabel}: ${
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

              <div
                className="flex flex-wrap items-center gap-2"
                role="tablist"
                aria-label="Filter shots by verdict"
              >
                {FILTERS.map((opt) => {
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

              <section aria-label="Checked shots" className="flex flex-col gap-6">
                {visibleRows.length === 0 ? (
                  <div className="rounded-xl border border-line bg-panel px-6 py-10 text-center">
                    <p className="text-[13.5px] text-muted">No shots match this filter.</p>
                  </div>
                ) : hasSheetPlan ? (
                  <>
                    {visibleRows
                      .filter((row) => row.inSheet)
                      .map(({ shot, shortLabel, fullLabel, result, masterInfo }) => (
                        <ShotCard
                          key={shot.id}
                          shot={shot}
                          shortLabel={shortLabel}
                          fullLabel={fullLabel}
                          result={result}
                          masterInfo={masterInfo}
                          masterShots={session.masterShots}
                          masterById={masterById}
                          canEdit={canEdit}
                          ticked={tickedIds.has(shot.id)}
                          onToggleTick={toggleTick}
                          saveError={resultErrors[shot.id] || ""}
                          onUpdateResult={onUpdateResult}
                        />
                      ))}

                    {visibleRows.some((row) => !row.inSheet) ? (
                      <div className="flex flex-col gap-4 pt-2">
                        <h2 className="border-b border-line/60 pb-2 font-mono text-[11px] uppercase tracking-[0.16em] text-muted">
                          Not in the sheet
                        </h2>
                        {visibleRows
                          .filter((row) => !row.inSheet)
                          .map(({ shot, shortLabel, fullLabel, result, masterInfo }) => (
                            <ShotCard
                              key={shot.id}
                              shot={shot}
                              shortLabel={shortLabel}
                              fullLabel={fullLabel}
                              result={result}
                              masterInfo={masterInfo}
                              masterShots={session.masterShots}
                              masterById={masterById}
                              canEdit={canEdit}
                              ticked={tickedIds.has(shot.id)}
                              onToggleTick={toggleTick}
                              saveError={resultErrors[shot.id] || ""}
                              onUpdateResult={onUpdateResult}
                            />
                          ))}
                      </div>
                    ) : null}
                  </>
                ) : (
                  visibleRows.map(({ shot, shortLabel, fullLabel, result, masterInfo }) => (
                    <ShotCard
                      key={shot.id}
                      shot={shot}
                      shortLabel={shortLabel}
                      fullLabel={fullLabel}
                      result={result}
                      masterInfo={masterInfo}
                      masterShots={session.masterShots}
                      masterById={masterById}
                      canEdit={canEdit}
                      ticked={tickedIds.has(shot.id)}
                      onToggleTick={toggleTick}
                      saveError={resultErrors[shot.id] || ""}
                      onUpdateResult={onUpdateResult}
                    />
                  ))
                )}
              </section>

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
                      {orderedRows.map(({ shot, shortLabel, result, masterInfo }) => {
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
                                {shortLabel}
                              </span>
                              {shot.name}
                            </td>
                            <td className="whitespace-nowrap px-5 py-3 text-muted">
                              {masterInfo.text}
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

      <div className="shrink-0 border-t border-line/60 bg-ink/90 px-8 py-3.5">
        <form onSubmit={handleRedoSubmit} className="mx-auto flex max-w-5xl flex-col gap-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                {validTickedIds.length} ticked
              </span>
              <button
                type="button"
                onClick={tickAllRedo}
                className="rounded-lg border border-line bg-raised px-2.5 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] text-ivory transition hover:border-amber/60 hover:text-amber"
              >
                Tick all redo
              </button>
              {validTickedIds.length > 0 ? (
                <button
                  type="button"
                  onClick={() => setTickedIds(new Set())}
                  className="rounded-lg border border-line px-2.5 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted transition hover:text-ivory"
                >
                  Clear
                </button>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div
                className="inline-flex rounded-lg border border-line bg-panel p-0.5"
                role="radiogroup"
                aria-label="Redo prompt mode"
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={effectiveMode === "individual"}
                  onClick={() => setRedoMode("individual")}
                  className={[
                    "rounded-md px-3 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] transition",
                    effectiveMode === "individual"
                      ? "bg-amber text-ink"
                      : "text-muted hover:text-ivory",
                  ].join(" ")}
                >
                  Individual
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={effectiveMode === "batch"}
                  disabled={!batchEligible}
                  onClick={() => {
                    if (batchEligible) setRedoMode("batch");
                  }}
                  title={batchDisabledReason || undefined}
                  className={[
                    "rounded-md px-3 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] transition",
                    effectiveMode === "batch"
                      ? "bg-amber text-ink"
                      : "text-muted hover:text-ivory",
                    !batchEligible ? "cursor-not-allowed opacity-40" : "",
                  ].join(" ")}
                >
                  Batch
                </button>
              </div>
              {!batchEligible ? (
                <span className="text-[11.5px] text-muted">{batchDisabledReason}</span>
              ) : null}
            </div>
          </div>

          <div className="flex items-center gap-3">
            <label htmlFor={instructionInputId} className="sr-only">
              Instruction for redo prompts
            </label>
            <input
              id={instructionInputId}
              type="text"
              value={instruction}
              onChange={(event) => setInstruction(event.target.value)}
              placeholder="Type here"
              className="min-w-0 flex-1 rounded-xl border border-line bg-panel px-4 py-2.5 text-[14px] text-ivory placeholder:text-muted/70 focus:border-amber/60 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!canSendRedo}
              className="shrink-0 rounded-xl bg-amber px-5 py-2.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted disabled:ring-1 disabled:ring-line"
            >
              {creatingRedo ? "Creating..." : "Send"}
            </button>
          </div>

          {createRedoError ? (
            <p role="alert" className="text-[12px] text-ember">
              {createRedoError}
            </p>
          ) : null}
        </form>
      </div>
    </div>
  );
}
