import { apiRequest, ACCESS_TOKEN_KEY } from './client'
import type { LoginResponse, User } from '../types/auth'

export async function login(email: string, password: string): Promise<User> {
  const response = await apiRequest<LoginResponse>(
    '/api/auth/login',
    {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    },
    { authenticated: false },
  )
  if (!response.access_token || !response.user?.id || !response.user.role?.name) {
    throw new Error('The server returned an unexpected sign-in response.')
  }
  window.sessionStorage.setItem(ACCESS_TOKEN_KEY, response.access_token)
  return response.user
}

export function getCurrentUser(): Promise<User> {
  return apiRequest<User>('/api/auth/me')
}

export function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<User> {
  return apiRequest<LoginResponse>('/api/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  }).then((response) => {
    if (!response.access_token || !response.user?.id) {
      throw new Error('The server returned an unexpected password-change response.')
    }
    window.sessionStorage.setItem(ACCESS_TOKEN_KEY, response.access_token)
    return response.user
  })
}

export function clearAccessToken(): void {
  window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
}

export function hasAccessToken(): boolean {
  return Boolean(window.sessionStorage.getItem(ACCESS_TOKEN_KEY))
}
