import { Check, Lock } from "lucide-react";
import { Link } from "react-router-dom";
import { OPTIMIZATION_MODULES } from "../utils/optimizationModules";

/**
 * Choose which optimization modules to audit.
 * access: {id: {enabled, allowed}} from /seo/modules. Switched-off modules are hidden;
 * modules outside the customer's plan are shown locked with an upgrade link.
 */
export default function ModulePicker({ value, onChange, disabled, access = {} }) {
  const visible = OPTIMIZATION_MODULES.filter((m) => access[m.id]?.enabled !== false);
  const allowedIds = visible.filter((m) => access[m.id]?.allowed !== false).map((m) => m.id);
  const locked = visible.length - allowedIds.length;
  const all = allowedIds.every((id) => value.includes(id));

  const toggle = (id) => {
    if (disabled || !allowedIds.includes(id)) return;
    const next = value.includes(id) ? value.filter((x) => x !== id) : [...value, id];
    if (next.length) onChange(allowedIds.filter((x) => next.includes(x))); // keep at least one
  };

  return (
    <section className="content-panel module-picker mb-4">
      <div className="panel-heading flex-wrap gap-2">
        <div>
          <h5>Choose what to audit</h5>
          <p>
            {value.length} of {allowedIds.length} available modules selected.
            {locked > 0 && <> {locked} more with a higher plan: <Link to="/billing">upgrade</Link>.</>}
          </p>
        </div>
        <div className="d-flex gap-2">
          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={disabled || all}
            onClick={() => onChange([...allowedIds])}>Select all</button>
          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={disabled || value.length <= 1}
            onClick={() => onChange([value[0]])}>Clear</button>
        </div>
      </div>
      <div className="module-chip-grid" role="group" aria-label="Optimization modules">
        {visible.map((m) => {
          const isLocked = !allowedIds.includes(m.id);
          const on = !isLocked && value.includes(m.id);
          const Icon = m.icon;
          return (
            <button
              key={m.id}
              type="button"
              role="checkbox"
              aria-checked={on}
              aria-disabled={isLocked}
              disabled={disabled || isLocked}
              className={`module-chip ${on ? "on" : ""} ${isLocked ? "locked" : ""}`}
              onClick={() => toggle(m.id)}
              title={isLocked ? `${m.name}: not included in your plan` : m.name}
            >
              <span className="module-chip-check">
                {isLocked ? <Lock size={11} /> : on && <Check size={12} strokeWidth={3} />}
              </span>
              <Icon size={16} />
              <span className="module-chip-text">
                <strong>{m.short}{isLocked && <em className="module-chip-lock"> Upgrade</em>}</strong>
                <small>{m.name}</small>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
