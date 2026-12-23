import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useState
} from "react";

import {
  loginRequest,
  registerRequest,
  registerCompleteRequest,
  getCurrentUser
} from "../services/authService";

export const AuthContext = createContext(null);

export function AuthProvider({ children }) {

  const [token, setToken] = useState(
    () => localStorage.getItem("seo_token")
  );

  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("seo_user") || "null");
    } catch {
      return null;
    }
  });

  const [loading, setLoading] = useState(
    () => Boolean(localStorage.getItem("seo_token"))
  );

  const refreshUser = useCallback(async () => {
    const activeToken = localStorage.getItem("seo_token");
    if (!activeToken) return null;
    try {
      const data = await getCurrentUser();
      if (data?.user) {
        setUser(data.user);
        return data.user;
      }
    } catch {
      // Ignore transient refresh errors
    }
    return null;
  }, []);

  // Verify saved token and restore user session
  useEffect(() => {
    let active = true;

    const verifySession = async () => {
      if (!token) {
        setLoading(false);
        return;
      }

      try {
        const data = await getCurrentUser();

        if (active) {
          setUser(data.user);
        }
      } catch (error) {
        if (active) {
          localStorage.removeItem("seo_token");
          localStorage.removeItem("seo_user");

          setToken(null);
          setUser(null);
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    verifySession();

    return () => {
      active = false;
    };
  }, [token]);

  // Keep user information in localStorage
  useEffect(() => {
    if (user) {
      localStorage.setItem("seo_user", JSON.stringify(user));
    } else {
      localStorage.removeItem("seo_user");
    }
  }, [user]);

  // Login
  const login = useCallback(async (email, password) => {
    const data = await loginRequest({
      email,
      password
    });

    const receivedToken = data.access_token;

    if (!receivedToken) {
      throw new Error("Access token was not received from the server.");
    }

    localStorage.setItem("seo_token", receivedToken);

    setToken(receivedToken);
    setUser(data.user);
    setLoading(false);

    return data;
  }, []);

  // Register
  const register = useCallback(async (payload) => {
    const data = await registerRequest(payload);

    if (data.access_token) {
      localStorage.setItem("seo_token", data.access_token);

      setToken(data.access_token);
      setUser(data.user);
      setLoading(false);
    }

    return data;
  }, []);

  // Registration step 3: create the password; stores the session the backend returns
  const completeRegistration = useCallback(async (payload) => {
    const data = await registerCompleteRequest(payload);

    localStorage.setItem("seo_token", data.access_token);
    setToken(data.access_token);
    setUser(data.user);
    setLoading(false);

    return data;
  }, []);

  // Logout
  const logout = useCallback(() => {
    localStorage.removeItem("seo_token");
    localStorage.removeItem("seo_user");

    setToken(null);
    setUser(null);
    setLoading(false);
  }, []);

  const value = useMemo(() => ({
    token,
    user,
    loading,
    isAuthenticated: Boolean(token && user),
    isSuperAdmin: user?.role === "super_admin",
    subscription: user?.subscription || null,
    credits: user?.credits || { initial: 0, used: 0, remaining: 0 },
    login,
    register,
    completeRegistration,
    logout,
    refreshUser
  }), [token, user, loading, login, register, completeRegistration, logout, refreshUser]);

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}
