import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, Lock, Mail } from "lucide-react";
import AuthLayout from "./AuthLayout";
import { AuthAlert, AuthInput, AuthSubmit } from "../components/AuthFields";
import { useAuth } from "../hooks/useAuth";

export default function Login() {
  const location = useLocation();
  const notice = location.state?.notice || ""; // e.g. after a password reset
  const [form, setForm] = useState({ email: location.state?.email || "", password: "" });
  const [error, setError] = useState("");
  const [errorKey, setErrorKey] = useState(0);
  const [notVerified, setNotVerified] = useState(false);
  const [busy, setBusy] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();

  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setNotVerified(false);
    setBusy(true);
    try {
      const data = await login(form.email, form.password);
      navigate(data?.user?.role === "super_admin" ? "/admin/overview" : "/dashboard");
    } catch (err) {
      setError(err.message);
      setErrorKey((k) => k + 1); // replay the shake on every failed attempt
      setNotVerified(err.code === "email_not_verified");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      heading={<>Welcome back to<br /><span>smarter SEO.</span></>}
      lead="Pick up where you left off: your audits, scores and AI fixes are waiting."
    >
      <p className="ax-eyebrow ax-in" style={{ "--i": 0 }}>WELCOME BACK</p>
      <h1 className="ax-title ax-in" style={{ "--i": 1 }}>Sign in to your account</h1>
      <p className="ax-sub ax-in" style={{ "--i": 2 }}>Enter your details to continue to your workspace.</p>

      {notice && !error && <AuthAlert type="info">{notice}</AuthAlert>}

      <div key={errorKey}>
        {error && (
          <AuthAlert>
            {error}
            {notVerified && <> <Link to="/register">Go to Register</Link></>}
          </AuthAlert>
        )}
      </div>

      <form onSubmit={submit} noValidate={false}>
        <AuthInput
          index={3}
          label="Email address"
          icon={Mail}
          type="email"
          name="email"
          autoComplete="email"
          value={form.email}
          onChange={change}
          placeholder="you@example.com"
          autoFocus
          required
        />
        <AuthInput
          index={4}
          label="Password"
          icon={Lock}
          type="password"
          name="password"
          autoComplete="current-password"
          value={form.password}
          onChange={change}
          placeholder="Enter your password"
          required
          extra={<Link to="/forgot-password" style={{ fontSize: 13, color: "#5856e8", textDecoration: "none" }}>Forgot password?</Link>}
        />

        <div style={{ height: 8 }} />
        <AuthSubmit index={5} busy={busy} busyText="Signing in...">Sign in</AuthSubmit>

        <div className="ax-in" style={{ "--i": 6 }}>
          <Link to="/" className="ax-btn-ghost"><ArrowLeft size={16} /> Back to home</Link>
        </div>
      </form>

      <p className="ax-switch ax-in" style={{ "--i": 7 }}>
        Don't have an account? <Link to="/register">Create account</Link>
      </p>
    </AuthLayout>
  );
}
