import { createBrowserRouter, Navigate } from "react-router-dom"
import HomeLayout from "@/layout/HomeLayout"
import TripFlowLayout from "@/templates/TripFlowLayout"
import Home from "@/pages/Home"
import Auth from "@/pages/Auth"
import NewTrip from "@/pages/NewTrip"
import InvitesSent from "@/pages/InvitesSent"
import TripPreferences from "@/pages/TripPreferences"
import TripLobby from "@/pages/TripLobby"
import Planning from "@/pages/Planning"
import TripHubLayout from "@/templates/TripHubLayout"
import HubOverview from "@/pages/hub/Overview"
import HubItinerary from "@/pages/hub/Itinerary"
import MyTrips from "@/pages/MyTrips"
import JoinTrip from "@/pages/JoinTrip"
import ProtectedRoute from "@/atoms/ProtectedRoute"
import ComingSoon from "@/pages/ComingSoon"
import NotFound from "@/pages/NotFound"
import RouteError from "@/pages/RouteError"

// Nav links whose pages aren't built yet. Each lands on ComingSoon instead of a blank screen;
// to ship one, give its entry a real element. App pages sit in the signed-in shell…
const comingSoonApp = [
  { path: "/explore",  title: "Explore" },
  { path: "/shared",   title: "Shared Trips" },
  { path: "/stats",    title: "Stats" },
  { path: "/settings", title: "Settings" },
]
// …and the sign-in page's and footer's links stay public: signed-out visitors click them too.
const comingSoonPublic = [
  { path: "/product",   title: "Product" },
  { path: "/community", title: "Community" },
  { path: "/pricing",   title: "Pricing" },
  { path: "/privacy",   title: "Privacy Policy" },
  { path: "/terms",     title: "Terms of Service" },
  { path: "/status",    title: "System Status" },
  { path: "/support",   title: "Support" },
]

const router = createBrowserRouter([
  {
    // One error screen for every page: a crash anywhere below lands here instead of on React
    // Router's default stack-trace page.
    errorElement: <RouteError />,
    children: [
      {
        element: <HomeLayout />,
        children: [
          { path: "/", element: <ProtectedRoute><Home /></ProtectedRoute> },
          { path: "/mytrips", element: <ProtectedRoute><MyTrips /></ProtectedRoute> },
          ...comingSoonApp.map(({ path, title }) => ({
            path,
            element: <ProtectedRoute><ComingSoon title={title} /></ProtectedRoute>,
          })),
        ],
      },
      {
        path: "/auth",
        element: <Auth />,
      },
      {
        element: <TripFlowLayout />,
        children: [
          { path: "/join/:inviteCode",   element: <JoinTrip /> },
          { path: "/trips/new",          element: <ProtectedRoute><NewTrip /></ProtectedRoute> },
          { path: "/trips/:tripId/invites-sent", element: <ProtectedRoute><InvitesSent /></ProtectedRoute> },
          { path: "/trips/:tripId/preferences", element: <ProtectedRoute><TripPreferences /></ProtectedRoute> },
          { path: "/trips/:tripId/lobby", element: <ProtectedRoute><TripLobby /></ProtectedRoute> },
          { path: "/trips/:tripId/planning", element: <ProtectedRoute><Planning /></ProtectedRoute> },
          ...comingSoonPublic.map(({ path, title }) => ({ path, element: <ComingSoon title={title} /> })),
          // Public on purpose: a signed-out visitor with a bad link should see this, not the sign-in page.
          { path: "*", element: <NotFound /> },
        ],
      },
      {
        // The hub fetches the itinerary once and shares it with every tab, so switching tabs
        // re-renders rather than refetches.
        path: "/trips/:tripId/hub",
        element: <ProtectedRoute><TripHubLayout /></ProtectedRoute>,
        children: [
          { index: true, element: <Navigate to="overview" replace /> },
          { path: "overview", element: <HubOverview /> },
          { path: "itinerary", element: <HubItinerary /> },
        ],
      },
    ],
  },
])

export default router
