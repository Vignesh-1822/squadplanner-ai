import { Navigate } from "react-router-dom"
import TripLoader from "@/molecules/TripLoader"
import { useAuth } from "@/store/authStore.jsx"

export default function ProtectedRoute({ children }) {
  const { user, loading } = useAuth()

  // Wait for the cookie check, so a signed-in user isn't bounced to /auth on refresh.
  if (loading) return <TripLoader />

  if (!user) return <Navigate to="/auth" replace />

  return children
}
