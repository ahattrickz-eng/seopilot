import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import AppLayout from "./components/AppLayout";
import ProtectedRoute from "./components/ProtectedRoute";
import AdminRoute from "./components/AdminRoute";
import AdminLayout from "./components/admin/AdminLayout";
import AdminLogin from "./pages/AdminLogin";

import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Register from "./pages/Register";
import ForgotPassword from "./pages/ForgotPassword";
import Dashboard from "./pages/Dashboard";
import Websites from "./pages/Websites";
import WebsiteAnalysis from "./pages/WebsiteAnalysis";
import SeoReport from "./pages/SeoReport";
import SharedReport from "./pages/SharedReport";
import Issues from "./pages/Issues";
import PageAnalysis from "./pages/PageAnalysis";
import Recommendations from "./pages/Recommendations";
import AiSolver from "./pages/AiSolver";
import Fixes from "./pages/Fixes";
import History from "./pages/History";
import Modules from "./pages/Modules";
import Settings from "./pages/Settings";
import Billing from "./pages/Billing";
import ApiKeys from "./pages/ApiKeys";
import AdminDashboard from "./pages/AdminDashboard";
import AdminUserDetail from "./pages/AdminUserDetail";
import AdminWebsiteDetail from "./pages/AdminWebsiteDetail";
import Loading from "./components/Loading";

// Insights Studio loads only when somebody opens it
const InsightsHome = lazy(() => import("./pages/insights/InsightsHome"));
const InsightsSource = lazy(() => import("./pages/insights/InsightsSource"));
const InsightsDashboard = lazy(() => import("./pages/insights/InsightsDashboard"));
const SharedInsights = lazy(() => import("./pages/insights/InsightsDashboard").then((m) => ({ default: m.SharedInsights })));
const GoogleReturn = lazy(() => import("./components/insights/GoogleFields").then((m) => ({ default: m.GoogleReturn })));
const later = (page) => <Suspense fallback={<Loading />}>{page}</Suspense>;

export default function App() {
  return (
    <BrowserRouter>
      <Routes>

        {/* Public landing page */}
        <Route path="/" element={<Landing />} />

        {/* Public auth pages */}
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />

        {/* Report opened from a share link: no sign-in */}
        <Route path="/shared/:token" element={<SharedReport />} />
        <Route path="/insights/shared/:token" element={later(<SharedInsights />)} />

        {/* Google sends people back here after signing in (in a small window, so without the menu) */}
        <Route path="/insights/google" element={<ProtectedRoute>{later(<GoogleReturn />)}</ProtectedRoute>} />

        {/* Protected user pages */}
        <Route
          element={
            <ProtectedRoute>
              <AppLayout />
            </ProtectedRoute>
          }
        >
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/websites" element={<Websites />} />
          <Route path="/analysis/:websiteId" element={<WebsiteAnalysis />} />
          <Route path="/report/:websiteId" element={<SeoReport />} />
          <Route path="/issues/:websiteId" element={<Issues />} />
          <Route path="/pages/:websiteId" element={<PageAnalysis />} />
          <Route
            path="/recommendations/:websiteId"
            element={<Recommendations />}
          />
          <Route path="/fixes/:websiteId" element={<Fixes />} />
          <Route path="/ai-solver/:websiteId" element={<AiSolver />} />
          <Route path="/modules" element={<Modules />} />
          <Route path="/modules/:websiteId" element={<Modules />} />
          <Route path="/modules/:websiteId/:moduleId" element={<Modules />} />
          <Route path="/history" element={<History />} />
          <Route path="/insights" element={later(<InsightsHome />)} />
          <Route path="/insights/sources/:sourceId" element={later(<InsightsSource />)} />
          <Route path="/insights/dashboards/:dashboardId" element={later(<InsightsDashboard />)} />
          <Route path="/billing" element={<Billing />} />
          <Route path="/api-keys" element={<ApiKeys />} />
          <Route path="/settings" element={<Settings />} />
        </Route>

        {/* Super Admin portal: its own login, layout and routes */}
        <Route path="/admin/login" element={<AdminLogin />} />
        <Route
          element={
            <AdminRoute>
              <AdminLayout />
            </AdminRoute>
          }
        >
          <Route path="/admin" element={<Navigate to="/admin/overview" replace />} />
          <Route path="/admin/users/:userId" element={<AdminUserDetail />} />
          <Route path="/admin/websites/:websiteId/modules" element={<Modules admin />} />
          <Route path="/admin/websites/:websiteId/modules/:moduleId" element={<Modules admin />} />
          <Route path="/admin/:section" element={<AdminDashboard />} />
          <Route path="/admin/websites/:websiteId" element={<AdminWebsiteDetail />} />
          <Route path="/developer/dashboard" element={<Navigate to="/admin" replace />} />
        </Route>

        {/* Invalid routes */}
        <Route path="*" element={<Navigate to="/" replace />} />

      </Routes>
    </BrowserRouter>
  );
}
