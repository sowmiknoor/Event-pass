import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { authApi } from "../api/endpoints.js";

const AuthContext = createContext(null);

export const DASHBOARD_BY_ROLE = {
  attendee: "/dashboard",
  organizer: "/organizer",
  gate_staff: "/staff",
  admin: "/admin",
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(
    () => authApi.me().then(setUser).catch(() => {
      localStorage.removeItem("eventpass_token");
      setUser(null);
    }),
    [],
  );

  useEffect(() => {
    if (!localStorage.getItem("eventpass_token")) return setLoading(false);
    refresh().finally(() => setLoading(false));
  }, [refresh]);

  const saveSession = (res) => {
    localStorage.setItem("eventpass_token", res.access_token);
    setUser(res.user);
    return res;
  };

  const value = {
    user,
    loading,
    refresh,
    can: (permission) => Boolean(user?.permissions?.includes(permission)),
    login: (email, password) => authApi.login(email, password).then(saveSession),
    register: (form) => authApi.register(form).then(saveSession),
    registerOrganizer: (form) => authApi.registerOrganizer(form).then(saveSession),
    logout: () => {
      localStorage.removeItem("eventpass_token");
      setUser(null);
    },
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
