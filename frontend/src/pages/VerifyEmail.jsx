import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { authApi } from "../api/endpoints.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { AuthCard } from "./Login.jsx";

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const { user, refresh } = useAuth();
  const [state, setState] = useState({ status: "working" });
  const once = useRef(false);

  useEffect(() => {
    if (once.current) return;
    once.current = true;
    authApi.verifyEmail(params.get("token") || "")
      .then(() => { setState({ status: "ok" }); if (user) refresh(); })
      .catch((e) => setState({ status: "error", message: e.message }));
  }, [params, user, refresh]);

  return (
    <AuthCard title="Email verification">
      {state.status === "working" && <p className="text-sm text-muted">Verifying…</p>}
      {state.status === "ok" && <p className="text-sm text-success">Your email address is verified.</p>}
      {state.status === "error" && <p className="text-sm text-danger">{state.message}</p>}
      <Link to={user ? "/" : "/login"} className="text-sm font-semibold text-brand">Continue</Link>
    </AuthCard>
  );
}
