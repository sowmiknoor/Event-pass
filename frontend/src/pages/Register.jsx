// Common workflow 1: attendees register with name, email, phone and password;
// organizers also submit organization details for administrator verification.
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DASHBOARD_BY_ROLE, useAuth } from "../auth/AuthContext.jsx";
import { Button, ErrorBox, Field, inputCls } from "../components/ui.jsx";
import { AuthCard } from "./Login.jsx";

const EMPTY = { name: "", email: "", phone: "", password: "", organization_name: "", contact_email: "",
  contact_phone: "", website: "", description: "" };

export default function Register() {
  const { register, registerOrganizer } = useAuth();
  const navigate = useNavigate();
  const [kind, setKind] = useState("attendee");
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const input = (key, type = "text", required = true) => (
    <input className={inputCls} type={type} required={required} value={form[key]} onChange={set(key)} />
  );

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const base = { name: form.name, email: form.email, phone: form.phone, password: form.password };
      const res = kind === "attendee"
        ? await register(base)
        : await registerOrganizer({ ...base, organization_name: form.organization_name,
            contact_email: form.contact_email || form.email, contact_phone: form.contact_phone || null,
            website: form.website || null, description: form.description || null });
      navigate(DASHBOARD_BY_ROLE[res.user.role]);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Create your account"
      subtitle={kind === "attendee" ? "Discover sessions that match your interests."
        : "Organizer accounts are reviewed by an administrator before you can publish events."}>
      <div className="grid grid-cols-2 gap-1 rounded-xl border border-line bg-canvas p-1">
        {[["attendee", "Attendee"], ["organizer", "Organizer"]].map(([k, label]) => (
          <button key={k} type="button" onClick={() => setKind(k)}
            className={`rounded-[9px] py-2 text-[13px] font-semibold ${kind === k ? "bg-brand text-white" : "text-muted"}`}>
            {label}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Full name">{input("name")}</Field>
        <Field label="Email">{input("email", "email")}</Field>
        <Field label="Phone number">{input("phone", "tel")}</Field>
        <Field label="Password" hint="At least 8 characters">{input("password", "password")}</Field>
        {kind === "organizer" && (
          <>
            <Field label="Organization name">{input("organization_name")}</Field>
            <Field label="Organization contact email" hint="Leave empty to use your email">
              {input("contact_email", "email", false)}
            </Field>
            <Field label="Organization phone">{input("contact_phone", "tel", false)}</Field>
            <Field label="Website">{input("website", "url", false)}</Field>
            <Field label="About the organization">
              <textarea className={inputCls} rows={3} value={form.description} onChange={set("description")} />
            </Field>
          </>
        )}
        <ErrorBox>{error}</ErrorBox>
        <Button type="submit" disabled={busy}>
          {busy ? "Creating…" : kind === "attendee" ? "Sign up" : "Submit for verification"}
        </Button>
      </form>
      <p className="text-sm text-muted">
        Already have an account? <Link to="/login" className="font-semibold text-brand">Log in</Link>
      </p>
    </AuthCard>
  );
}
