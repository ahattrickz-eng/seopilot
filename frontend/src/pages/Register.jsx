import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, Building2, Check, KeyRound, Lock, Mail, MailCheck, PartyPopper, User, X } from "lucide-react";
import AuthLayout from "./AuthLayout";
import OtpVerify from "../components/OtpVerify";
import { AuthAlert, AuthInput, AuthSubmit } from "../components/AuthFields";
import { useAuth } from "../hooks/useAuth";
import { registerStartRequest, registerVerifyRequest, resendOtpRequest } from "../services/authService";

const STEPS = [
  { label: "Your details", icon: User },
  { label: "Verify email", icon: MailCheck },
  { label: "Set password", icon: KeyRound },
];

const PASSWORD_RULES = [
  { test: (p) => p.length >= 8, label: "At least 8 characters" },
  { test: (p) => /[A-Z]/.test(p), label: "1 capital letter (A-Z)" },
  { test: (p) => /\d/.test(p), label: "1 number (0-9)" },
  { test: (p) => /[^A-Za-z0-9]/.test(p), label: "1 symbol (!@#$...)" },
];

function Stepper({ step }) {
  return (
    <div className="ax-stepper ax-in" style={{ "--i": 0 }}>
      <div className="ax-stepper-track">
        <span className="ax-stepper-fill" style={{ width: `${(Math.min(step, 2) / 2) * 100}%` }} />
      </div>
      {STEPS.map((s, i) => {
        const Icon = s.icon;
        const state = step > i ? "done" : step === i ? "active" : "";
        return (
          <div key={s.label} className={`ax-step ${state}`}>
            <span className="ax-step-dot">{step > i ? <Check size={16} strokeWidth={3} /> : <Icon size={16} />}</span>
            <span className="ax-step-label">{s.label}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function Register() {
  const [step, setStep] = useState(0); // 0 details, 1 otp, 2 password, 3 done
  const [dir, setDir] = useState("next");
  const [form, setForm] = useState({ name: "", company: "", email: "", password: "", confirm: "" });
  const [setupToken, setSetupToken] = useState("");
  const [cooldown, setCooldown] = useState(60);
  const [error, setError] = useState("");
  const [errorKey, setErrorKey] = useState(0);
  const [busy, setBusy] = useState(false);

  const { completeRegistration } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const prefillUrl = location.state?.prefillUrl || "";

  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const fail = (err) => { setError(err.message); setErrorKey((k) => k + 1); };
  const go = (next) => { setError(""); setDir(next > step ? "next" : "back"); setStep(next); };

  // Step 1: name + email
  const submitDetails = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data = await registerStartRequest({ name: form.name.trim(), company: form.company.trim(), email: form.email.trim() });
      setForm((f) => ({ ...f, email: data.email }));
      setCooldown(data.resend_cooldown_seconds || 60);
      go(1);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  // Step 2: OTP
  const verifyCode = async (code) => {
    const data = await registerVerifyRequest({ email: form.email, otp: code });
    setSetupToken(data.setup_token);
    setTimeout(() => go(2), 600); // let the green "verified" state show
  };

  // Step 3: password
  const passed = PASSWORD_RULES.map((r) => r.test(form.password));
  const allPassed = passed.every(Boolean);
  const matches = form.confirm.length > 0 && form.confirm === form.password;

  const submitPassword = async (e) => {
    e.preventDefault();
    if (!allPassed) return fail(new Error("Your password does not meet all the rules yet."));
    if (!matches) return fail(new Error("Passwords do not match."));
    setError("");
    setBusy(true);
    try {
      await completeRegistration({
        email: form.email,
        setup_token: setupToken,
        password: form.password,
        confirm_password: form.confirm,
      });
      go(3);
    } catch (err) {
      fail(err);
      setBusy(false);
    }
  };

  useEffect(() => {
    if (step !== 3) return undefined;
    const t = setTimeout(
      () => navigate(prefillUrl ? "/websites" : "/dashboard", prefillUrl ? { state: { prefillUrl } } : undefined),
      1800
    );
    return () => clearTimeout(t);
  }, [step, navigate, prefillUrl]);

  return (
    <AuthLayout
      step={step}
      heading={<>Start growing your<br /><span>search traffic.</span></>}
      lead="Create a free account in 3 quick steps and get your first SEO audit in minutes."
    >
      {step < 3 && <Stepper step={step} />}

      <div className="ax-flip-stage">
        <div key={step} className={`ax-flip ${dir}`}>
          <div key={errorKey}>{error && step !== 1 && <AuthAlert>{error}</AuthAlert>}</div>

          {step === 0 && (
            <>
              <p className="ax-eyebrow">STEP 1 OF 3</p>
              <h1 className="ax-title">Create your account</h1>
              <p className="ax-sub">Tell us who you are. We'll send a code to verify your email.</p>
              <form onSubmit={submitDetails}>
                <AuthInput index={1} label="Full name" icon={User} name="name" autoComplete="name"
                  value={form.name} onChange={change} placeholder="Your name" minLength={2} maxLength={100} autoFocus required />
                <AuthInput index={2} label="Company name" icon={Building2} name="company" autoComplete="organization"
                  value={form.company} onChange={change} placeholder="Your company (optional)" maxLength={120}
                  extra={<span className="ax-optional">Optional</span>} />
                <AuthInput index={3} label="Email address" icon={Mail} type="email" name="email" autoComplete="email"
                  value={form.email} onChange={change} placeholder="you@example.com" required />
                <div style={{ height: 6 }} />
                <AuthSubmit index={4} busy={busy} busyText="Sending code...">Send verification code</AuthSubmit>
                <div className="ax-in" style={{ "--i": 5 }}>
                  <Link to="/" className="ax-btn-ghost"><ArrowLeft size={16} /> Back to home</Link>
                </div>
              </form>
              <p className="ax-switch ax-in" style={{ "--i": 6 }}>
                Already registered? <Link to="/login">Sign in</Link>
              </p>
            </>
          )}

          {step === 1 && (
            <>
              <p className="ax-eyebrow">STEP 2 OF 3</p>
              <h1 className="ax-title">Check your email</h1>
              <p className="ax-sub">
                Enter the 6-digit code we sent to <span className="ax-otp-email">{form.email}</span>.
                It expires in 10 minutes.
              </p>
              <OtpVerify
                email={form.email}
                cooldown={cooldown}
                onVerify={verifyCode}
                onResend={() => resendOtpRequest(form.email)}
              />
              <button type="button" className="ax-btn-ghost" onClick={() => go(0)}>
                <ArrowLeft size={16} /> Change name or email
              </button>
            </>
          )}

          {step === 2 && (
            <>
              <p className="ax-eyebrow">STEP 3 OF 3</p>
              <h1 className="ax-title">Create your password</h1>
              <p className="ax-sub">Almost done! Choose a strong password for <span className="ax-otp-email">{form.email}</span>.</p>
              <form onSubmit={submitPassword}>
                <AuthInput index={1} label="New password" icon={Lock} type="password" name="password"
                  autoComplete="new-password" maxLength={72} value={form.password} onChange={change}
                  placeholder="Create a strong password" autoFocus required />

                <ul className="ax-rules ax-in" style={{ "--i": 2 }}>
                  {PASSWORD_RULES.map((r, i) => (
                    <li key={r.label} className={passed[i] ? "ok" : ""}>
                      <span className="ax-rule-dot">{passed[i] ? <Check size={11} strokeWidth={3.5} /> : null}</span>
                      {r.label}
                    </li>
                  ))}
                </ul>

                <AuthInput index={3} label="Confirm password" icon={Lock} type="password" name="confirm"
                  autoComplete="new-password" maxLength={72} value={form.confirm} onChange={change}
                  placeholder="Type it again" required>
                  {form.confirm && (
                    <div className={`ax-match ${matches ? "ok" : "bad"}`}>
                      {matches ? <><Check size={13} strokeWidth={3} /> Passwords match</> : <><X size={13} strokeWidth={3} /> Passwords do not match</>}
                    </div>
                  )}
                </AuthInput>

                <AuthSubmit index={4} busy={busy} busyText="Creating account..." disabled={!allPassed || !matches}>
                  Create account
                </AuthSubmit>
              </form>
            </>
          )}

          {step === 3 && (
            <div className="ax-done">
              <div className="ax-done-badge">
                <span className="ax-done-ring" />
                <Check size={40} strokeWidth={3} />
              </div>
              <h1 className="ax-title">You're all set! <PartyPopper size={26} className="ax-party" /></h1>
              <p className="ax-sub">Your account is ready. Taking you to your dashboard...</p>
              <div className="ax-done-bar"><span /></div>
            </div>
          )}
        </div>
      </div>
    </AuthLayout>
  );
}
