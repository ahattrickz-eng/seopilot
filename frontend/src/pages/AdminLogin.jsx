import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { Lock, Mail } from "lucide-react";
import AuthLayout from "./AuthLayout";
import { AuthAlert, AuthInput, AuthSubmit } from "../components/AuthFields";
import { useAuth } from "../hooks/useAuth";

/** Sign-in page for the super admin portal. Customer accounts are refused here. */
export default function AdminLogin() {
  const [form, setForm] = useState({ email: "", password: "" });
  const [error, setError] = useState("");
  const [errorKey, setErrorKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const { login, logout, isAuthenticated, isSuperAdmin, loading } = useAuth();
  const navigate = useNavigate();

  if (!loading && isAuthenticated && isSuperAdmin) {
    return <Navigate to="/admin/overview" replace />;
  }

  const change = (e) => setForm({ ...form, [e.target.name]: e.target.value });

  const fail = (message) => {
    setError(message);
    setErrorKey((k) => k + 1);
  };

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data = await login(form.email, form.password);
      if (data?.user?.role !== "super_admin") {
        logout();
        fail("This account does not have admin access. Customers sign in on the main login page.");
        return;
      }
      navigate("/admin/overview", { replace: true });
    } catch (err) {
      fail(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      heading={<>Super admin<br /><span>control centre.</span></>}
      lead="Customers, subscriptions, credits, reports and platform settings in one place."
    >
      <p className="ax-eyebrow ax-in" style={{ "--i": 0 }}>ADMIN PORTAL</p>
      <h1 className="ax-title ax-in" style={{ "--i": 1 }}>Admin sign in</h1>
      <p className="ax-sub ax-in" style={{ "--i": 2 }}>Restricted area. Super admin accounts only.</p>

      <div key={errorKey}>{error && <AuthAlert>{error}</AuthAlert>}</div>

      <form onSubmit={submit}>
        <AuthInput
          index={3}
          label="Admin email"
          icon={Mail}
          type="email"
          name="email"
          autoComplete="username"
          value={form.email}
          onChange={change}
          placeholder="admin@yourcompany.com"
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
        <AuthSubmit index={5} busy={busy} busyText="Signing in...">Sign in to admin</AuthSubmit>
      </form>

      <p className="ax-switch ax-in" style={{ "--i": 6 }}>
        Not an admin? <Link to="/login">Customer sign in</Link>
      </p>
    </AuthLayout>
  );
}
