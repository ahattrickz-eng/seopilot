import { Cpu, Info, Wand2, Wrench, Code2, Hand } from "lucide-react";

const AUTOFIX_STYLE = {
  wordpress: { icon: Wand2, tone: "ok", label: "Auto-fix available" },
  shopify: { icon: Wand2, tone: "info", label: "Auto-fix planned" },
  api_partial: { icon: Wrench, tone: "warn", label: "Partial auto-fix" },
  code_access: { icon: Code2, tone: "warn", label: "Needs code access" },
  manual: { icon: Hand, tone: "muted", label: "Manual fixes" },
};

const TONES = {
  ok: { bg: "#ecfdf5", border: "#a7f3d0", color: "#065f46" },
  info: { bg: "#eff6ff", border: "#bfdbfe", color: "#1e40af" },
  warn: { bg: "#fffbeb", border: "#fde68a", color: "#92400e" },
  muted: { bg: "#f9fafb", border: "#e5e7eb", color: "#374151" },
};

/**
 * Shows the detected technology stack of a website, grouped by category,
 * plus how SEO Pilot can apply fixes on its main platform.
 * Pass `data` = report.technologies.
 */
export default function TechStackCard({ data, className = "" }) {
  if (!data) return null;
  const techs = data.technologies || [];
  const style = AUTOFIX_STYLE[data.autofix_level] || AUTOFIX_STYLE.manual;
  const tone = TONES[style.tone];
  const FixIcon = style.icon;

  // Group by first category, keeping detector order
  const groups = [];
  const index = {};
  techs.forEach((t) => {
    const cat = t.categories?.[0] || "Other";
    if (!(cat in index)) {
      index[cat] = groups.length;
      groups.push({ cat, items: [] });
    }
    groups[index[cat]].items.push(t);
  });

  return (
    <section className={`content-panel ${className}`}>
      <div className="panel-heading flex-wrap gap-2">
        <div>
          <h5 className="d-flex align-items-center gap-2 mb-1">
            <Cpu size={18} style={{ color: "var(--brand-600)" }} /> Technology stack
          </h5>
          <p>
            {techs.length
              ? `${techs.length} technologies detected from HTML, scripts, headers and cookies.`
              : "No known technologies detected (custom or hand-coded site)."}
          </p>
        </div>
        <div
          className="d-flex align-items-center gap-2 px-3 py-2 rounded-3"
          style={{ background: tone.bg, border: `1px solid ${tone.border}`, color: tone.color, maxWidth: 460 }}
        >
          <FixIcon size={18} className="flex-shrink-0" />
          <div style={{ lineHeight: 1.35 }}>
            <strong style={{ fontSize: 13.5 }}>
              {data.primary_platform ? `${data.primary_platform}${data.primary_platform_version ? ` ${data.primary_platform_version}` : ""} · ` : ""}
              {style.label}
            </strong>
            <div style={{ fontSize: 12.5 }}>{data.autofix_message}</div>
          </div>
        </div>
      </div>

      {groups.length > 0 && (
        <div className="row g-3">
          {groups.map((g) => (
            <div key={g.cat} className="col-sm-6 col-lg-4 col-xl-3">
              <div className="h-100 p-3 rounded-3" style={{ background: "#fafbff", border: "1px solid var(--line)" }}>
                <div className="text-uppercase fw-semibold mb-2" style={{ fontSize: 11, letterSpacing: ".06em", color: "var(--ink-500)" }}>
                  {g.cat}
                </div>
                <div className="d-flex flex-wrap gap-2">
                  {g.items.map((t) => (
                    <span
                      key={t.name}
                      className="d-inline-flex align-items-center gap-1 px-2 py-1 rounded-2"
                      style={{
                        background: "#fff",
                        border: "1px solid var(--line)",
                        fontSize: 13,
                        fontWeight: 600,
                        color: "var(--ink-900)",
                        opacity: t.confidence < 100 ? 0.75 : 1,
                      }}
                      title={`${t.evidence}${t.found_on ? ` — ${t.found_on}` : ""}${t.confidence < 100 ? " (likely)" : ""}`}
                    >
                      {t.name}
                      {t.version && <span style={{ color: "var(--ink-500)", fontWeight: 500 }}>{t.version}</span>}
                      {t.confidence < 100 && <Info size={12} style={{ color: "var(--ink-400)" }} />}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
      {techs.some((t) => t.confidence < 100) && (
        <small className="text-muted d-block mt-2">
          <Info size={12} /> Faded items are implied by another technology (e.g. WordPress implies PHP) rather than seen directly. Hover any item to see the evidence.
        </small>
      )}
    </section>
  );
}
