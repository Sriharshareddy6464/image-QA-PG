const CATEGORY_LABELS = {
  character: "Character consistency",
  environment: "Environment consistency",
  composition: "Camera composition",
  prompt: "Prompt adherence",
  other: "Other findings",
};

const CATEGORY_ORDER = ["character", "environment", "composition", "prompt", "other"];

const STATUS_LABEL = {
  pass: "Pass",
  partial: "Partial",
  failed: "Failed",
  inconclusive: "Inconclusive",
};

const STATUS_STYLE = {
  pass: { text: "text-sage", dot: "bg-sage", pill: "border-sage/35 text-sage" },
  partial: { text: "text-amber", dot: "bg-amber", pill: "border-amber/35 text-amber" },
  failed: { text: "text-ember", dot: "bg-ember", pill: "border-ember/40 text-ember" },
  inconclusive: { text: "text-muted", dot: "bg-muted/60", pill: "border-line text-muted" },
};

const SEVERITY_RANK = { high: 0, medium: 1, low: 2, none: 3 };
const STATUS_RANK = { failed: 0, partial: 1, inconclusive: 2, pass: 3 };

function severityBar(check) {
  if (check.status === "inconclusive") return "border-l-line";
  if (check.severity === "high") return "border-l-ember";
  if (check.severity === "medium") return "border-l-amber";
  return "border-l-muted/60";
}

function summarizeCategories(checks) {
  const worst = new Map();
  for (const check of checks) {
    const current = worst.get(check.category);
    if (!current || STATUS_RANK[check.status] < STATUS_RANK[current]) {
      worst.set(check.category, check.status);
    }
  }
  return CATEGORY_ORDER.filter((category) => worst.has(category)).map((category) => ({
    category,
    status: worst.get(category),
  }));
}

export default function QAReport({ report }) {
  const issues = report.checks
    .filter((check) => check.status !== "pass")
    .map((check, index) => ({ check, index }))
    .sort(
      (a, b) =>
        SEVERITY_RANK[a.check.severity] - SEVERITY_RANK[b.check.severity] ||
        STATUS_RANK[a.check.status] - STATUS_RANK[b.check.status] ||
        a.index - b.index,
    )
    .map(({ check }) => check);

  const categories = summarizeCategories(report.checks);
  const passed = report.status === "pass";

  return (
    <section className="animate-[fadeup_400ms_ease-out] overflow-hidden rounded-xl border border-line bg-panel">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line px-6 py-5">
        <div>
          <p className="eyebrow mb-2">Production QA Report</p>
          <h2 className="font-display text-[30px] leading-none text-ivory">
            {passed ? "Clear to use" : "Needs revision"}
          </h2>
        </div>
        <div className="flex flex-col items-end gap-2">
          <span
            className={[
              "inline-flex items-center gap-2 rounded-full border px-3 py-1 font-mono text-[9px] uppercase tracking-[0.18em]",
              passed ? "border-sage/40 text-sage" : "border-amber/50 text-amber",
            ].join(" ")}
          >
            <span
              className={["h-1.5 w-1.5 rounded-full", passed ? "bg-sage" : "bg-amber"].join(
                " ",
              )}
            />
            {passed ? "Pass" : "Needs revision"}
          </span>
          <span className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted">
            {report.checks.length} checks · {issues.length} open
          </span>
        </div>
      </header>

      <div className="space-y-8 px-6 py-6">
        <p className="max-w-3xl text-[13.5px] leading-relaxed text-ivory/80">
          {report.summary}
        </p>

        {categories.length ? (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {categories.map(({ category, status }) => {
              const style = STATUS_STYLE[status];
              return (
                <div
                  key={category}
                  className="rounded-lg border border-line/70 bg-ink/40 px-3.5 py-3"
                >
                  <p className="font-mono text-[9px] uppercase leading-relaxed tracking-[0.14em] text-muted">
                    {CATEGORY_LABELS[category]}
                  </p>
                  <p
                    className={[
                      "mt-1.5 flex items-center gap-2 text-[12px] font-medium",
                      style.text,
                    ].join(" ")}
                  >
                    <span className={["h-1 w-1 rounded-full", style.dot].join(" ")} />
                    {STATUS_LABEL[status]}
                  </p>
                </div>
              );
            })}
          </div>
        ) : null}

        <div>
          <h3 className="eyebrow mb-3">Detected issues</h3>
          {issues.length ? (
            <div className="space-y-2.5">
              {issues.map((check) => {
                const style = STATUS_STYLE[check.status];
                return (
                  <article
                    key={`${check.category}-${check.item}`}
                    className={[
                      "rounded-lg border border-l-2 border-line/80 bg-ink/30 px-4 py-3.5",
                      severityBar(check),
                    ].join(" ")}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="text-[13.5px] font-medium text-ivory">{check.item}</h4>
                      <div className="flex items-center gap-1.5">
                        {check.severity !== "none" ? (
                          <span className="rounded-full border border-line px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-muted">
                            {check.severity}
                          </span>
                        ) : null}
                        <span
                          className={[
                            "rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em]",
                            style.pill,
                          ].join(" ")}
                        >
                          {STATUS_LABEL[check.status]}
                        </span>
                      </div>
                    </div>
                    <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">
                      {check.explanation}
                    </p>
                    <dl className="mt-3 grid gap-3 border-t border-line/60 pt-3 sm:grid-cols-2">
                      <div>
                        <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/70">
                          Expected
                        </dt>
                        <dd className="mt-1 text-[12.5px] leading-relaxed text-ivory/80">
                          {check.expected}
                        </dd>
                      </div>
                      <div>
                        <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/70">
                          Observed
                        </dt>
                        <dd className="mt-1 text-[12.5px] leading-relaxed text-ivory/80">
                          {check.observed}
                        </dd>
                      </div>
                    </dl>
                  </article>
                );
              })}
            </div>
          ) : (
            <p className="rounded-lg border border-sage/25 bg-sage/[0.04] px-4 py-3 text-[12.5px] leading-relaxed text-sage">
              No deviations detected across the extracted requirements.
            </p>
          )}
        </div>

        {report.correction_strategy.length ? (
          <div>
            <h3 className="eyebrow mb-3">Correction strategy</h3>
            <ol className="space-y-2">
              {report.correction_strategy.map((step, index) => (
                <li key={step} className="flex gap-3 text-[12.5px] leading-relaxed text-ivory/80">
                  <span className="mt-0.5 font-mono text-[10px] tabular-nums text-amber">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  {step}
                </li>
              ))}
            </ol>
          </div>
        ) : null}
      </div>
    </section>
  );
}
