import { Navigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

/**
 * Strict route guard for the Super Admin pages (/admin).
 * Normal clients are immediately redirected away; backend APIs independently enforce 403.
 */
export default function AdminRoute({ children }) {
  const { isAuthenticated, user, loading } = useAuth();

  if (loading) {
    return (
      <div className="d-flex justify-content-center align-items-center min-vh-100">
        <div className="spinner-border text-primary" role="status">
          <span className="visually-hidden">Loading...</span>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/admin/login" replace />;
  }

  if (user?.role !== "super_admin") {
    return <Navigate to="/dashboard" replace />;
  }

  return children;
}
