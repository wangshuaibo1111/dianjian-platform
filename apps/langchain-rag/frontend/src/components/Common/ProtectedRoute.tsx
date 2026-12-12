import { Navigate } from 'react-router-dom'
import { useAuthStore } from '../../stores/authStore'
import { getAccessToken } from '../../utils/tokenStorage'

export default function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const token = getAccessToken()

  if (!token && !isAuthenticated) {
    return <Navigate to="/login" replace />
  }
  return <>{children}</>
}
