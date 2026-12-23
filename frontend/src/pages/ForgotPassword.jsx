import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, KeyRound, Lock, Mail } from "lucide-react";
import AuthLayout from "./AuthLayout";
import { AuthAlert, AuthInput, AuthSubmit } from "../components/AuthFields";
import { forgotPasswordRequest, resetPasswordRequest } from "../services/authService";

const RULES = [
  { test: (p) => p.length >= 8, text: "8+ characters" },
  { test: (p) => /[A-Z]/.test(p), text: "1 capital letter" },
  { test: (p) => /\d/.test(p), text: "1 number" },
  { test: (p) => /[^A-Za-z0-9]/.test(p), text: "1 symbol" },
];

/** Forgot password: 1) email -> code sent, 2) code + new password. */
export default function ForgotPassword() {
  const navigate = useNavigate();
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

  const rulesOk = RULES.every((r) => r.test(pw));
  const matches = pw && pw === confirm;

  const sendCode = async (e) => {
    e?.preventDefault();
    setBusy(true); setError(""); setInfo("");
    try {
      const res = await forgotPasswordRequest(email.trim());
      setInfo(res.message);
      setStep(2);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const reset = async (e) => {
    e.preventDefault();
    if (!rulesOk || !matches) return;
    setBusy(true); setError("");
    try {
      const res = await resetPasswordRequest({ email: email.trim(), otp: otp.trim(), new_password: pw });
      navigate("/login", { state: { notice: res.message, email: email.trim() } });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      heading={<>Locked out?<br /><span>Let's fix that.</span></>}
      lead="We'll email you a 6-digit code so you can choose a new password."
    >
      <p className="ax-eyebrow ax-in" style={{ "--i": 0 }}>RESET PASSWORD</p>
      <h1 className="ax-title ax-in" style={{ "--i": 1 }}>{step === 1 ? "Forgot your password?" : "Choose a new password"}</h1>
      <p className="ax-sub ax-in" style={{ "--i": 2 }}>
        {step === 1 ? "Enter the email you sign in with." : <>Enter the code sent to <strong>{email}</strong>.</>}
      </p>

      {error && <AuthAlert>{error}</AuthAlert>}
      {info && step === 2 && <AuthAlert type="info">{info}</AuthAlert>}

      {step === 1 ? (
        <form onSubmit={sendCode}>
          <AuthInput index={3} label="Email address" icon={Mail} type="email" name="email" autoComplete="email"
            value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoFocus required />
          <div style={{ height: 8 }} />
          <AuthSubmit index={4} busy={busy} busyText="Sending code...">Send reset code</AuthSubmit>
        </form>
      ) : (
        <form onSubmit={reset}>
          <AuthInput index={3} label="6-digit code" icon={KeyRound} name="otp" inputMode="numeric" autoComplete="one-time-code"
            value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 10))} placeholder="123456" autoFocus required
            extra={<button type="button" className="ax-link-btn" onClick={sendCode} disabled={busy}
              style={{ background: "none", border: 0, padding: 0, color: "#5856e8", fontSize: 13, cursor: "pointer" }}>Resend code</button>} />
          <AuthInput index={4} label="New password" icon={Lock} type="password" name="new_password" autoComplete="new-password"
            value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Create a strong password" required>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
              {RULES.map((r) => (
                <span key={r.text} style={{ fontSize: 12, padding: "2px 8px", borderRadius: 999,
                  background: r.test(pw) ? "#e7f6ee" : "#f2f4f7", color: r.test(pw) ? "#067647" : "#667085" }}>
                  {r.test(pw) ? "✓ " : ""}{r.text}
                </span>
              ))}
            </div>
          </AuthInput>
          <AuthInput index={5} label="Confirm new password" icon={Lock} type="password" name="confirm" autoComplete="new-password"
            value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="Type it again" required>
            {confirm && !matches && <div style={{ fontSize: 12, color: "#d92d20", marginTop: 6 }}>Passwords don't match.</div>}
          </AuthInput>
          <div style={{ height: 8 }} />
          <AuthSubmit index={6} busy={busy} busyText="Saving..." disabled={!otp || !rulesOk || !matches}>Set new password</AuthSubmit>
          <div className="ax-in" style={{ "--i": 7 }}>
            <button type="button" className="ax-btn-ghost" onClick={() => { setStep(1); setOtp(""); setError(""); }}>
              <ArrowLeft size={16} /> Use a different email
            </button>
          </div>
        </form>
      )}

      <p className="ax-switch ax-in" style={{ "--i": 8 }}>
        Remembered it? <Link to="/login">Back to sign in</Link>
      </p>
    </AuthLayout>
  );
}
