
import { Navigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

export default function ProtectedRoute({ children }) {
  const { isAuthenticated, isSuperAdmin, loading } = useAuth();

  // Wait until the saved token is verified
  if (loading) {
    return (
      <div className="d-flex justify-content-center align-items-center min-vh-100">
        <div className="spinner-border text-primary" role="status">
          <span className="visually-hidden">Loading...</span>
        </div>
      </div>
    );
  }

  // Redirect users who are not logged in
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  // The super admin works in the separate admin portal, not the customer app
  if (isSuperAdmin) {
    return <Navigate to="/admin/overview" replace />;
  }

  return children;
}
