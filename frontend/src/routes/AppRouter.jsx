import { Suspense, lazy } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import Layout from "../components/Layout";
import ProtectedRoute from "../components/ProtectedRoute";
import DiscoverPage from "../pages/DiscoverPage";
import LoginPage from "../pages/LoginPage";
import NotFoundPage from "../pages/NotFoundPage";

const AchievementsPage = lazy(() => import("../pages/AchievementsPage"));
const AdminDashboardPage = lazy(() => import("../pages/AdminDashboardPage"));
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
          <div className="card">
            <p className="muted">Loading CineMate...</p>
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
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/users/:userId" element={<ProfilePage />} />
            <Route path="/admin" element={<AdminDashboardPage />} />
          </Route>

          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
