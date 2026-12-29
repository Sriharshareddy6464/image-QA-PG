import { useId, useRef, useState } from "react";
import SessionTitleEditor from "./SessionTitleEditor";
import {
  formatFileSize,
  formatRejectedMessage,
  IMAGE_ACCEPT,
  SHEET_ACCEPT,
} from "./fileValidation";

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

function FileIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4 shrink-0 text-muted"
      aria-hidden="true"
    >
      <path
        d="M6.5 3.5h7l4 4v13a1.5 1.5 0 0 1-1.5 1.5h-9.5a1.5 1.5 0 0 1-1.5-1.5v-15.5a1.5 1.5 0 0 1 1.5-1.5Z"
        strokeLinejoin="round"
      />
      <path d="M13.5 3.5v4h4" strokeLinejoin="round" />
    </svg>
  );
}

export default function QuerySourceView({
  session,
  plan,
  planError,
  masterUpload,
  sheetUploading,
  sheetError,
  removeError,
  removingIds,
  onRename,
  onAddMasterShots,
  onRetryMasterShots,
  onUploadSheets,
  onLinkSceneMaster,
  onRemoveFile,
  onContinue,
}) {
  const masterInputId = useId();
  const sheetInputId = useId();
  const masterInputRef = useRef(null);
  const sheetInputRef = useRef(null);

  const [masterDragging, setMasterDragging] = useState(false);
  const [sheetDragging, setSheetDragging] = useState(false);

  const canContinue = Boolean(session.id) && session.masterShots.length > 0;
  const masterRejectedMsg = formatRejectedMessage(masterUpload.rejected, "image");
  const hasMasterFailed = masterUpload.failedFiles.length > 0;
  const counts = plan?.counts;
  const planMasters = Array.isArray(plan?.masters) ? plan.masters : [];
  const planProblems = Array.isArray(plan?.problems) ? plan.problems : [];
  const uploadedSheets = [
    session.masterSheet ? { file: session.masterSheet, label: "Master sheet" } : null,
    session.shotSheet ? { file: session.shotSheet, label: "Production sheet" } : null,
  ].filter(Boolean);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />
      </div>

      <div className="relative flex-1 overflow-y-auto px-8 py-8">
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-6">
          <div>
            <h1 className="font-display text-[38px] leading-[1.1] tracking-[-0.01em] text-ivory">
              Add the source
            </h1>
            <p className="mt-1.5 text-[14px] text-muted">What we compare with</p>
          </div>

          {removeError ? (
            <p
              role="alert"
              className="rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
            >
              {removeError}
            </p>
          ) : null}

          {/* Master shots upload block */}
          <section
            aria-labelledby={`${masterInputId}-heading`}
            onDragOver={(event) => {
              event.preventDefault();
              setMasterDragging(true);
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget)) {
                setMasterDragging(false);
              }
            }}
            onDrop={(event) => {
              event.preventDefault();
              setMasterDragging(false);
              onAddMasterShots(event.dataTransfer.files);
            }}
            className={[
              "rounded-xl border bg-panel p-5 transition",
              masterDragging ? "border-amber bg-raised" : "border-line",
            ].join(" ")}
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2
                  id={`${masterInputId}-heading`}
                  className="text-[15px] font-medium text-ivory"
                >
                  Master shots
                </h2>
                <p className="mt-0.5 text-[12.5px] text-muted">
                  One or more images (PNG, JPG, WebP, up to 25 MB each). Drop files here or
                  choose from disk.
                </p>
              </div>

              <div>
                <label htmlFor={masterInputId} className="sr-only">
                  Upload master shots
                </label>
                <input
                  ref={masterInputRef}
                  id={masterInputId}
                  type="file"
                  multiple
                  accept={IMAGE_ACCEPT}
                  onChange={(event) => {
                    onAddMasterShots(event.target.files);
                    event.target.value = "";
                  }}
                  className="sr-only"
                />
                <button
                  type="button"
                  onClick={() => masterInputRef.current?.click()}
                  className="rounded-lg border border-line bg-raised px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber"
                >
                  Choose images
                </button>
              </div>
            </div>

            {masterUpload.active ? (
              <p aria-live="polite" className="mt-3 text-[12.5px] text-amber-soft">
                Uploading {masterUpload.done} of {masterUpload.total}
              </p>
            ) : null}

            {masterRejectedMsg ? (
              <p
                role="alert"
                className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
              >
                {masterRejectedMsg}
              </p>
            ) : null}

            {hasMasterFailed ? (
              <div
                role="alert"
                className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
              >
                <span>
                  {masterUpload.failedFiles.length}{" "}
                  {masterUpload.failedFiles.length === 1 ? "file" : "files"} failed to upload.{" "}
                  {masterUpload.error}
                </span>
                <button
                  type="button"
                  disabled={masterUpload.active}
                  onClick={onRetryMasterShots}
                  className="shrink-0 rounded-md border border-ember/60 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.14em] text-ivory transition hover:bg-ember/20 disabled:opacity-50"
                >
                  Retry
                </button>
              </div>
            ) : null}

            {session.masterShots.length > 0 ? (
              <ul className="mt-4 grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-5">
                {session.masterShots.map((file) => {
                  const removing = removingIds.has(file.id);
                  return (
                    <li
                      key={file.id}
                      className="group relative overflow-hidden rounded-lg border border-line bg-ink"
                    >
                      <div className="aspect-[4/3] w-full overflow-hidden bg-raised">
                        {file.url ? (
                          <img
                            src={file.url}
                            alt={file.name}
                            className="h-full w-full object-cover"
                          />
                        ) : null}
                      </div>
                      <p
                        title={file.name}
                        className="truncate px-2 py-1.5 text-[11px] text-muted"
                      >
                        {file.name}
                      </p>
                      <button
                        type="button"
                        disabled={removing}
                        onClick={() => onRemoveFile(file.id)}
                        aria-label={`Remove ${file.name}`}
                        className="absolute right-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-ink/90 text-ivory transition hover:border-ember hover:text-ember disabled:opacity-40"
                      >
                        <CloseIcon />
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </section>

          {/* Shot division sheets upload block */}
          <section
            aria-labelledby={`${sheetInputId}-heading`}
            onDragOver={(event) => {
              event.preventDefault();
              setSheetDragging(true);
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget)) {
                setSheetDragging(false);
              }
            }}
            onDrop={(event) => {
              event.preventDefault();
              setSheetDragging(false);
              onUploadSheets(event.dataTransfer.files);
            }}
            className={[
              "rounded-xl border bg-panel p-5 transition",
              sheetDragging ? "border-amber bg-raised" : "border-line",
            ].join(" ")}
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2
                  id={`${sheetInputId}-heading`}
                  className="text-[15px] font-medium text-ivory"
                >
                  Shot division sheets
                </h2>
                <p className="mt-0.5 text-[12.5px] text-muted">
                  MasterShot and Production Shots sheets (xlsx or csv, both can be added at once).
                </p>
              </div>

              <div>
                <label htmlFor={sheetInputId} className="sr-only">
                  Upload shot division sheets
                </label>
                <input
                  ref={sheetInputRef}
                  id={sheetInputId}
                  type="file"
                  multiple
                  accept={SHEET_ACCEPT}
                  onChange={(event) => {
                    onUploadSheets(event.target.files);
                    event.target.value = "";
                  }}
                  className="sr-only"
                />
                <button
                  type="button"
                  disabled={sheetUploading}
                  onClick={() => sheetInputRef.current?.click()}
                  className="rounded-lg border border-line bg-raised px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber disabled:opacity-50"
                >
                  {sheetUploading
                    ? "Uploading..."
                    : uploadedSheets.length > 0
                      ? "Add or replace sheets"
                      : "Choose sheets"}
                </button>
              </div>
            </div>

            {sheetError ? (
              <p
                role="alert"
                className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
              >
                {sheetError}
              </p>
            ) : null}

            {planError ? (
              <p
                role="alert"
                className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
              >
                {planError}
              </p>
            ) : null}

            {uploadedSheets.length > 0 ? (
              <div className="mt-4 flex flex-col gap-2">
                {uploadedSheets.map(({ file, label }) => (
                  <div
                    key={file.id}
                    className="flex items-center justify-between gap-3 rounded-lg border border-line bg-ink px-3.5 py-2.5"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <FileIcon />
                      <span className="shrink-0 rounded-full border border-line bg-raised px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-muted">
                        {label}
                      </span>
                      <span className="truncate text-[13px] text-ivory">
                        {file.name}
                      </span>
                      <span className="shrink-0 font-mono text-[10px] text-muted">
                        {formatFileSize(file.size)}
                      </span>
                    </div>
                    <button
                      type="button"
                      disabled={removingIds.has(file.id)}
                      onClick={() => onRemoveFile(file.id)}
                      aria-label={`Remove ${file.name}`}
                      className="shrink-0 rounded-md border border-line px-2.5 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted transition hover:border-ember hover:text-ember disabled:opacity-40"
                    >
                      Remove
                    </button>
                  </div>
                ))}
              </div>
            ) : null}

            {counts && counts.total > 0 ? (
              <p className="mt-3 text-[13px] text-ivory">
                {counts.total} shots: {counts.new} new, {counts.reuse} reused, {counts.inserts}{" "}
                {counts.inserts === 1 ? "insert" : "inserts"}
              </p>
            ) : null}

            {planProblems.length > 0 ? (
              <div className="mt-3 rounded-lg border border-amber/40 bg-amber/10 px-3 py-2 text-[12px] text-amber-soft">
                <p className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-amber">
                  Sheet notes ({planProblems.length})
                </p>
                <ul className="mt-1.5 list-disc space-y-1 pl-4">
                  {planProblems.slice(0, 8).map((prob, idx) => (
                    <li key={`${prob.sheet}-${prob.row}-${idx}`}>
                      {prob.row ? `Row ${prob.row}: ` : ""}
                      {prob.text}
                    </li>
                  ))}
                  {planProblems.length > 8 ? (
                    <li>And {planProblems.length - 8} more.</li>
                  ) : null}
                </ul>
              </div>
            ) : null}

            {planMasters.length > 0 ? (
              <div className="mt-4 border-t border-line/60 pt-4">
                <h3 className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                  Match scenes to master shots
                </h3>
                <ul className="mt-3 flex flex-col gap-2.5">
                  {planMasters.map((item) => {
                    const selectId = `${sheetInputId}-scene-${item.scene}`;
                    const peopleSummary =
                      item.people?.length > 0
                        ? `${item.people_count ?? item.people.length} people: ${item.people.join(", ")}`
                        : item.people_count != null
                          ? `${item.people_count} people`
                          : "No people listed";
                    return (
                      <li
                        key={item.scene}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-ink px-3.5 py-2.5"
                      >
                        <div className="min-w-0">
                          <p className="text-[13.5px] font-medium text-ivory">
                            Scene {item.scene}
                          </p>
                          <p className="mt-0.5 text-[12px] text-muted">{peopleSummary}</p>
                        </div>
                        <div className="flex items-center gap-2">
                          <label htmlFor={selectId} className="sr-only">
                            Master shot for Scene {item.scene}
                          </label>
                          <select
                            id={selectId}
                            disabled={session.masterShots.length === 0}
                            value={item.master_id ?? ""}
                            onChange={(event) =>
                              onLinkSceneMaster(item.scene, event.target.value || null)
                            }
                            className="max-w-[260px] rounded-lg border border-line bg-raised px-2.5 py-1.5 text-[12.5px] text-ivory focus:border-amber/60 focus:outline-none disabled:opacity-50"
                          >
                            <option value="">
                              {session.masterShots.length === 0
                                ? "Upload master shots first"
                                : "Choose master shot..."}
                            </option>
                            {session.masterShots.map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.name}
                              </option>
                            ))}
                          </select>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}
          </section>

          <div className="flex items-center justify-end pt-2">
            <button
              type="button"
              disabled={!canContinue}
              onClick={onContinue}
              className="rounded-lg bg-amber px-6 py-2.5 text-[13.5px] font-semibold text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted disabled:ring-1 disabled:ring-line"
            >
              Continue
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
