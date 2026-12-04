"use strict";

import { useEffect, useState } from "react";
import { getCurrentUser, login as loginRequest, setAccessToken, setUnauthorizedHandler } from "./api.js";
import { AuthContext } from "./auth-context.js";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);

  function logout() {
    setAccessToken(null);
    setUser(null);
  }

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, []);

  async function login(username, password) {
    const result = await loginRequest({ username, password });
    setAccessToken(result.access_token);
    try {
      const profile = await getCurrentUser();
      setUser(profile);
      return profile;
    } catch (error) {
      logout();
      throw error;
    }
  }

  return <AuthContext.Provider value={{ user, login, logout }}>{children}</AuthContext.Provider>;
}
