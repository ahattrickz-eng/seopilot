import { useState } from "react";
import { AlertCircle, ArrowRight, Eye, EyeOff, Info } from "lucide-react";

export function AuthInput({ label, icon: Icon, type = "text", index = 0, extra, children, ...props }) {
  const [show, setShow] = useState(false);
  const isPassword = type === "password";

  return (
    <div className="ax-field ax-in" style={{ "--i": index }}>
      <div className="ax-label-row">
        <label className="ax-label" htmlFor={props.id || props.name}>{label}</label>
        {extra}
      </div>
      <div className="ax-input-wrap">
        {Icon && <Icon size={18} className="ax-input-icon" />}
        <input
          id={props.id || props.name}
          className="ax-input"
          type={isPassword && show ? "text" : type}
          {...props}
        />
        {isPassword && (
          <button
            type="button"
            className="ax-eye"
            onClick={() => setShow((s) => !s)}
            aria-label={show ? "Hide password" : "Show password"}
          >
            {show ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        )}
      </div>
      {children}
    </div>
  );
}

export function AuthAlert({ type = "error", children }) {
  if (!children) return null;
  const Icon = type === "error" ? AlertCircle : Info;
  return (
    <div className={`ax-alert ${type}`} role={type === "error" ? "alert" : "status"}>
      <Icon size={17} />
      <div>{children}</div>
    </div>
  );
}

export function AuthSubmit({ busy, busyText, children, index = 0, disabled }) {
  return (
    <div className="ax-in" style={{ "--i": index }}>
      <button type="submit" className="ax-btn" disabled={busy || disabled}>
        {busy ? (
          <>
            <span className="ax-spinner" /> {busyText}
          </>
        ) : (
          <>
            {children} <ArrowRight size={18} className="ax-arrow" />
          </>
        )}
      </button>
    </div>
  );
}

/** Score 0-4 for the password strength meter. */
export function passwordStrength(pw) {
  if (!pw) return 0;
  let score = 0;
  if (pw.length >= 8) score++;
  if (pw.length >= 12) score++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) score++;
  if (pw.length < 8) return 1;
  return Math.max(1, Math.min(4, score));
}

export const STRENGTH_LABELS = ["", "Weak", "Fair", "Good", "Strong"];
