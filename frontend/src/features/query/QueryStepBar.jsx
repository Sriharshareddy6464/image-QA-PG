function CheckIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      className="h-3 w-3 shrink-0"
      aria-hidden="true"
    >
      <path d="M5 13l4 4L19 7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function QueryStepBar({
  currentStep,
  hasSessionId,
  hasMaster,
  hasShots,
  run,
  redoPrompts,
  onSelectStep,
}) {
  const hasRun = Boolean(run);
  const runDone = run?.status === "done";
  const hasRedoWithTake = Array.isArray(redoPrompts)
    ? redoPrompts.some((p) => Array.isArray(p.takes) && p.takes.length > 0)
    : false;
  const hasRedoPrompts = Array.isArray(redoPrompts) && redoPrompts.length > 0;

  const steps = [
    {
      num: 1,
      label: "Add source",
      done: hasMaster,
      enabled: true,
      disabledReason: "",
    },
    {
      num: 2,
      label: "Add shots",
      done: hasShots,
      enabled: hasSessionId && hasMaster,
      disabledReason: "Add master shots first",
    },
    {
      num: 3,
      label: "Check results",
      done: runDone,
      enabled: hasSessionId && (hasShots || hasRun),
      disabledReason: !hasMaster ? "Add master shots first" : "Add shots first",
    },
    {
      num: 4,
      label: "Redo",
      done: hasRedoWithTake,
      enabled: hasSessionId && (hasRun || hasRedoPrompts),
      disabledReason: !hasShots ? "Add shots first" : "Run a check first",
    },
  ];

  let guidance = "";
  if (currentStep === 1) {
    guidance = hasMaster
      ? "Add shot division sheets if you have them, then press Continue."
      : "Add your master shots, then press Continue.";
  } else if (currentStep === 2) {
    if (!hasShots) {
      guidance = "Upload your production shots, then press Send to start the check.";
    } else if (hasRun) {
      guidance = "Your shots are uploaded. Press Send to check again, or open Check results.";
    } else {
      guidance = "Link your shots if you have a sheet, then press Send to start the check.";
    }
  } else if (currentStep === 3) {
    if (!hasRun) {
      guidance = "No check has run yet. Open Add shots and press Send.";
    } else if (run.status === "queued" || run.status === "running") {
      guidance = "Checking your shots now. Results update automatically.";
    } else {
      guidance = "Mark each shot Correct, Wrong or Redo. Tick shots and press Send to make redo prompts.";
    }
  } else if (currentStep === 4) {
    if (!hasRedoPrompts) {
      guidance = "No redo prompts yet. Mark shots on Check results and press Send to make one.";
    } else if (!hasRedoWithTake) {
      guidance = "Copy a prompt, make a new image, and upload it as take 2.";
    } else {
      guidance = "Click Check again on a prompt to compare and judge the new takes.";
    }
  }

  return (
    <div className="shrink-0 border-b border-line/60 bg-panel/45 px-8 py-3">
      <nav aria-label="Query session steps" className="flex flex-wrap items-center gap-2">
        {steps.map((step) => {
          const isCurrent = currentStep === step.num;
          const baseClasses = [
            "inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-[12px] transition",
          ];
          if (isCurrent) {
            baseClasses.push("border-amber/60 bg-amber/15 font-medium text-ivory");
          } else if (step.enabled) {
            baseClasses.push(
              "border-line bg-ink text-muted hover:border-ivory/35 hover:text-ivory",
            );
          } else {
            baseClasses.push("cursor-not-allowed border-line/50 bg-ink/50 text-muted/60");
          }

          return (
            <button
              key={step.num}
              type="button"
              disabled={!step.enabled}
              aria-current={isCurrent ? "step" : undefined}
              title={!step.enabled ? step.disabledReason : undefined}
              onClick={() => {
                if (step.enabled) onSelectStep(step.num);
              }}
              className={baseClasses.join(" ")}
            >
              <span
                className={[
                  "inline-flex h-4.5 w-4.5 items-center justify-center rounded-full font-mono text-[9.5px]",
                  step.done
                    ? "bg-sage/20 text-sage"
                    : isCurrent
                      ? "bg-amber text-ink"
                      : "bg-raised text-muted",
                ].join(" ")}
                style={{ width: 18, height: 18 }}
              >
                {step.done ? <CheckIcon /> : step.num}
              </span>
              <span className="whitespace-nowrap">
                {step.num} {step.label}
              </span>
              {!step.enabled && step.disabledReason ? (
                <span className="hidden text-[11px] text-muted/60 xl:inline">
                  — {step.disabledReason}
                </span>
              ) : null}
            </button>
          );
        })}
      </nav>
      {guidance ? (
        <p className="mt-2 text-[12.5px] text-muted">{guidance}</p>
      ) : null}
    </div>
  );
}
