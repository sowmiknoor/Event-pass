import { Navigate } from "react-router-dom";
import { DASHBOARD_BY_ROLE, useAuth } from "../auth/AuthContext.jsx";
import { Spinner } from "./ui.jsx";

export default function ProtectedRoute({ roles, children }) {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to={DASHBOARD_BY_ROLE[user.role]} replace />;
  return children;
}
