import { createContext } from 'react'
import type { User } from '../types/auth'

export type AuthContextValue = {
  user: User | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (email: string, password: string) => Promise<void>
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>
  logout: () => void
  refreshUser: () => Promise<User>
}

export const AuthContext = createContext<AuthContextValue | null>(null)
