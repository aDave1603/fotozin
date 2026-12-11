import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import { AuthProvider, getDashboardPathForRole, useAuth } from "./context/AuthContext";
import AdminDashboard from "./pages/AdminDashboard";
import AdminBillingPage from "./pages/AdminBillingPage";
import EventsPage, { EventCreatePage, EventDetailPage } from "./pages/EventsPage";
import EventMediaPage from "./pages/EventMediaPage";
import EventAiPage from "./pages/EventAiPage";
import EventPeoplePage from "./pages/EventPeoplePage";
import EventQRCodesPage, { QRRedirectPage } from "./pages/EventQRCodesPage";
import EventAnalyticsPage from "./pages/EventAnalyticsPage";
import LoginPage from "./pages/LoginPage";
import MarketingHomePage from "./pages/MarketingHomePage";
import PhotographerDashboard from "./pages/PhotographerDashboard";
import PhotographerSubscriptionsPage from "./pages/PhotographerSubscriptionsPage";
import PublicGalleryPage from "./pages/PublicGalleryPage";
import RegisterPhotographerPage from "./pages/RegisterPhotographerPage";

function RootRoute() {
  const { isAuthenticated, loading, user } = useAuth();
  if (loading) return null;
  if (isAuthenticated) {
    return <Navigate to={getDashboardPathForRole(user.role)} replace />;
  }
  return <MarketingHomePage />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<RootRoute />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register/photographer" element={<RegisterPhotographerPage />} />
          <Route path="/gallery/:publicToken" element={<PublicGalleryPage />} />
          <Route path="/qr/:qrToken" element={<QRRedirectPage />} />

          <Route
            path="/admin"
            element={
              <ProtectedRoute allowedRoles={["super_admin"]}>
                <AdminDashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/admin/subscriptions"
            element={
              <ProtectedRoute allowedRoles={["super_admin"]}>
                <AdminBillingPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <PhotographerDashboard />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/subscription"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <PhotographerSubscriptionsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/new"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventCreatePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventDetailPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/media"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventMediaPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/people"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventPeoplePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/people/unassigned"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventPeoplePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/people/groups/:groupId"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventPeoplePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/people/processing"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventAiPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/qr-codes"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventQRCodesPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/photographer/events/:eventId/analytics"
            element={
              <ProtectedRoute allowedRoles={["photographer"]}>
                <EventAnalyticsPage />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
