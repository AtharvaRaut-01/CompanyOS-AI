import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { ApiError, subscribeToSessionExpired } from '../api/client'
import {
  changePassword as changePasswordRequest,
  clearAccessToken,
  getCurrentUser,
  hasAccessToken,
  login as loginRequest,
} from '../api/auth'
import type { User } from '../types/auth'
import { AuthContext } from './context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(() => hasAccessToken())

  useEffect(() => {
    let active = true
    const unsubscribe = subscribeToSessionExpired(() => {
      if (active) {
        setUser(null)
        setIsLoading(false)
      }
    })

    if (!hasAccessToken()) {
      return () => {
        active = false
        unsubscribe()
      }
    }

    void getCurrentUser()
      .then((currentUser) => {
        if (active) setUser(currentUser)
      })
      .catch((error: unknown) => {
        if (active && !(error instanceof ApiError && error.status === 401)) {
          setUser(null)
        }
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const authenticatedUser = await loginRequest(email, password)
    setUser(authenticatedUser)
  }, [])

  const logout = useCallback(() => {
    clearAccessToken()
    setUser(null)
  }, [])

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      const updatedUser = await changePasswordRequest(currentPassword, newPassword)
      setUser(updatedUser)
    },
    [],
  )

  const refreshUser = useCallback(async () => {
    const currentUser = await getCurrentUser()
    setUser(currentUser)
    return currentUser
  }, [])

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: user !== null,
      isLoading,
      login,
      changePassword,
      logout,
      refreshUser,
    }),
    [user, isLoading, login, changePassword, logout, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
