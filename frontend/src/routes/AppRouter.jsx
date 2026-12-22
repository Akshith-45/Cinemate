import { Suspense, lazy } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import AdminLayout from "../components/AdminLayout";
import Layout from "../components/Layout";
import ProtectedRoute from "../components/ProtectedRoute";
import DiscoverPage from "../pages/DiscoverPage";

const NotFoundPage = lazy(() => import("../pages/NotFoundPage"));
const LoginPage = lazy(() => import("../pages/LoginPage"));
const MessagesPage = lazy(() => import("../pages/MessagesPage"));

const AchievementsPage = lazy(() => import("../pages/AchievementsPage"));
const AdminDashboardPage = lazy(() => import("../pages/AdminDashboardPage"));
const AdminIntegrationsPage = lazy(() => import("../pages/AdminIntegrationsPage"));
const AdminLoginPage = lazy(() => import("../pages/AdminLoginPage"));
const AssistantPage = lazy(() => import("../pages/AssistantPage"));
const CollectionDetailPage = lazy(() => import("../pages/CollectionDetailPage"));
const CollectionsPage = lazy(() => import("../pages/CollectionsPage"));
const FeedPage = lazy(() => import("../pages/FeedPage"));
const FoundationStatusPage = lazy(() => import("../pages/FoundationStatusPage"));
const FriendsPage = lazy(() => import("../pages/FriendsPage"));
const GenreDiscoveryPage = lazy(() => import("../pages/GenreDiscoveryPage"));
const GistPage = lazy(() => import("../pages/GistPage"));
const MovieDetailsPage = lazy(() => import("../pages/MovieDetailsPage"));
const NotificationsPage = lazy(() => import("../pages/NotificationsPage"));
const OnboardingPage = lazy(() => import("../pages/OnboardingPage"));
const PersonDetailPage = lazy(() => import("../pages/PersonDetailPage"));
const ProfilePage = lazy(() => import("../pages/ProfilePage"));
const QuizLobbyPage = lazy(() => import("../pages/QuizLobbyPage"));
const QuizRoomPage = lazy(() => import("../pages/QuizRoomPage"));
const WrappedPage = lazy(() => import("../pages/WrappedPage"));

export default function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense
        fallback={
          <div className="cm-route-skeleton" aria-busy="true" aria-label="Loading page">
            <div className="card skeleton-hero">
              <div className="skeleton-line skeleton-line-sm" />
              <div className="skeleton-line skeleton-line-lg" />
              <div className="skeleton-line" />
            </div>
            <div className="movie-grid">
              {Array.from({ length: 6 }).map((_, idx) => (
                <div key={idx} className="movie-card">
                  <div className="movie-poster-wrap skeleton-block" />
                  <div className="movie-card-body">
                    <div className="skeleton-line skeleton-line-lg" />
                    <div className="skeleton-line skeleton-line-sm" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        }
      >
        <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<DiscoverPage />} />
          <Route path="/discover" element={<DiscoverPage />} />
          <Route path="/genres" element={<GenreDiscoveryPage />} />
          <Route path="/genres/:genreId" element={<GenreDiscoveryPage />} />
          <Route path="/people" element={<PersonDetailPage />} />
          <Route path="/people/:personId" element={<PersonDetailPage />} />
          <Route path="/collections" element={<CollectionsPage />} />
          <Route path="/collections/:collectionRef" element={<CollectionDetailPage />} />
          <Route path="/movies/:tmdbId" element={<MovieDetailsPage mediaType="movie" />} />
          <Route path="/tv/:tmdbId" element={<MovieDetailsPage mediaType="tv" />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/status" element={<FoundationStatusPage />} />

          <Route element={<ProtectedRoute requireOnboarded={false} />}>
            <Route path="/onboarding" element={<OnboardingPage />} />
          </Route>

          <Route element={<ProtectedRoute requireOnboarded={true} />}>
            <Route path="/feed" element={<FeedPage />} />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="/gist" element={<GistPage />} />
            <Route path="/wrapped" element={<WrappedPage />} />
            <Route path="/achievements" element={<AchievementsPage />} />
            <Route path="/battles" element={<QuizLobbyPage />} />
            <Route path="/battles/:roomId" element={<QuizRoomPage />} />
            <Route path="/friends" element={<FriendsPage />} />
            <Route path="/messages" element={<MessagesPage />} />
            <Route path="/messages/:conversationId" element={<MessagesPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/users/:userId" element={<ProfilePage />} />
          </Route>

          <Route path="*" element={<NotFoundPage />} />
        </Route>

        <Route element={<AdminLayout />}>
          <Route path="/admin/login" element={<AdminLoginPage />} />
          <Route
            element={
              <ProtectedRoute
                requireOnboarded={false}
                allowedRoles={["admin"]}
                loginPath="/admin/login"
              />
            }
          >
            <Route path="/admin" element={<AdminDashboardPage />} />
            <Route path="/admin/integrations" element={<AdminIntegrationsPage />} />
          </Route>
        </Route>
      </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
