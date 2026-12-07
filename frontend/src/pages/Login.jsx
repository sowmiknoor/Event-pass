import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { DASHBOARD_BY_ROLE, useAuth } from "../auth/AuthContext.jsx";
import { Button, ErrorBox, Field, inputCls } from "../components/ui.jsx";

export function AuthCard({ title, subtitle, children }) {
  return (
    <div className="mx-auto mt-6 flex max-w-md flex-col gap-5 rounded-[14px] border border-line bg-white p-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-bold text-ink">{title}</h1>
        {subtitle && <p className="text-sm text-muted">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}

export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={DASHBOARD_BY_ROLE[user.role]} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const { user } = await login(form.email, form.password);
      navigate(DASHBOARD_BY_ROLE[user.role]);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Log in"
      subtitle="One login for attendees, organizers, gate staff and administrators. You will be taken to your own dashboard.">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Email">
          <input className={inputCls} type="email" required value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </Field>
        <Field label="Password">
          <input className={inputCls} type="password" required value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
        <ErrorBox>{error}</ErrorBox>
        <Button type="submit" disabled={busy}>{busy ? "Logging in…" : "Log in"}</Button>
      </form>
      <p className="text-sm text-muted">
        No account? <Link to="/register" className="font-semibold text-brand">Sign up</Link>
      </p>
    </AuthCard>
  );
}
