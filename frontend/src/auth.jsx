import { createContext, useContext, useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router";

import * as session from "./api.js";
import { Loading, Notice } from "./components.jsx";

const AuthContext = createContext(null);

/** const { user, isAdmin, login, logout } = useAuth(). `user` is null for a guest. */
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [starting, setStarting] = useState(true);

  async function loadUser() {
    setUser(await session.api.get("/api/auth/me/"));
  }

  useEffect(() => {
    session.setSessionExpiredHandler(() => setUser(null));
    session
      .restoreSession()
      .then((loggedIn) => loggedIn && loadUser())
      .catch(() => {}) // The server cannot be reached. The page itself will show that.
      .finally(() => setStarting(false));
  }, []);

  async function login(email, password) {
    await session.login(email, password);
    await loadUser();
  }

  async function logout() {
    // The tokens are forgotten even if the server cannot be told. The refresh token then simply expires.
    await session.logout().catch(() => {});
    // A full page load, so nothing of this user stays in memory, not even the page they were on.
    window.location.assign("/");
  }

  if (starting) return <Loading />;
  const isAdmin = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";
  return <AuthContext value={{ user, isAdmin, login, logout }}>{children}</AuthContext>;
}

/** Only for convenience: the API checks the role again on every request. */
export function CustomerOnly({ children }) {
  const { user, isAdmin } = useAuth();
  if (!user) return <ToLogin />;
  return isAdmin ? <Notice>This page is for customers. Admin accounts do not shop.</Notice> : children;
}

export function AdminOnly({ children }) {
  const { user, isAdmin } = useAuth();
  if (!user) return <ToLogin />;
  return isAdmin ? children : <Notice>This page is for admins.</Notice>;
}

function ToLogin() {
  const location = useLocation();
  return <Navigate to="/login" replace state={{ from: location.pathname }} />;
}
