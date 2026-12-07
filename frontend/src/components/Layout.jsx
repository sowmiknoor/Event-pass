import { useState } from "react";
import { Outlet } from "react-router-dom";
import { authApi } from "../api/endpoints.js";
import { useAuth } from "../auth/AuthContext.jsx";
import TopNav from "./TopNav.jsx";

function VerifyEmailBanner() {
  const [sent, setSent] = useState(null);
  const resend = () => authApi.requestVerification().then(setSent).catch(() => {});
  return (
    <div className="border-b border-warning/20 bg-warning-soft px-6 py-2 text-center text-[13px] text-warning lg:px-10">
      Please verify your email address.{" "}
      {sent ? (
        sent.dev_verification_url ? (
          <a href={sent.dev_verification_url} className="font-semibold underline">Dev: open verification link</a>
        ) : (
          "Link sent - check your inbox."
        )
      ) : (
        <button type="button" onClick={resend} className="font-semibold underline">Resend link</button>
      )}
    </div>
  );
}

export default function Layout() {
  const { user } = useAuth();
  return (
    <div className="min-h-screen bg-canvas">
      <TopNav />
      {user && !user.email_verified && <VerifyEmailBanner />}
      <main className="mx-auto w-full max-w-[1440px] px-6 pb-16 pt-9 lg:px-20">
        <Outlet />
      </main>
    </div>
  );
}
