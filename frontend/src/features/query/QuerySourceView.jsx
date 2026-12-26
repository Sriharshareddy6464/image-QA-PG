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
  masterUpload,
  sheetUploading,
  sheetError,
  removeError,
  removingIds,
  onRename,
  onAddMasterShots,
  onRetryMasterShots,
  onSetShotSheet,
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

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />
      </div>

      <div className="flex-1 overflow-y-auto px-8 py-8">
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

          {/* Shot division sheet upload block */}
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
              onSetShotSheet(event.dataTransfer.files);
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
                  Shot division sheet
                </h2>
                <p className="mt-0.5 text-[12.5px] text-muted">
                  One file: xlsx, csv, pdf, docx, md, txt.
                </p>
              </div>

              <div>
                <label htmlFor={sheetInputId} className="sr-only">
                  Upload shot division sheet
                </label>
                <input
                  ref={sheetInputRef}
                  id={sheetInputId}
                  type="file"
                  accept={SHEET_ACCEPT}
                  onChange={(event) => {
                    onSetShotSheet(event.target.files);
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
                    : session.shotSheet
                      ? "Replace file"
                      : "Choose file"}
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

            {session.shotSheet ? (
              <div className="mt-4 flex items-center justify-between gap-3 rounded-lg border border-line bg-ink px-3.5 py-2.5">
                <div className="flex min-w-0 items-center gap-2.5">
                  <FileIcon />
                  <span className="truncate text-[13px] text-ivory">
                    {session.shotSheet.name}
                  </span>
                  <span className="shrink-0 font-mono text-[10px] text-muted">
                    {formatFileSize(session.shotSheet.size)}
                  </span>
                </div>
                <button
                  type="button"
                  disabled={removingIds.has(session.shotSheet.id)}
                  onClick={() => onRemoveFile(session.shotSheet.id)}
                  aria-label={`Remove ${session.shotSheet.name}`}
                  className="shrink-0 rounded-md border border-line px-2.5 py-1 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted transition hover:border-ember hover:text-ember disabled:opacity-40"
                >
                  Remove
                </button>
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
