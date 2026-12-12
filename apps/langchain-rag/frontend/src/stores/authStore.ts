import { create } from 'zustand'
import type { UserInfo } from '../api/auth'
import { clearTokens } from '../utils/tokenStorage'

interface AuthState {
  user: UserInfo | null
  isAuthenticated: boolean
  isAdmin: boolean
  setUser: (user: UserInfo | null) => void
  logout: () => void
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  isAuthenticated: false,
  isAdmin: false,
  setUser: (user) =>
    set({
      user,
      isAuthenticated: !!user,
      isAdmin: user?.role === 'admin',
    }),
  logout: () => {
    clearTokens()
    set({ user: null, isAuthenticated: false, isAdmin: false })
  },
}))
