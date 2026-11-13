export type User = {
  id: string
  name: string
  email: string
  is_active: boolean
  must_change_password: boolean
  password_changed_at: string | null
  created_at: string
  updated_at: string
  role: {
    id: string
    name: string
    description: string | null
  }
}

export type LoginResponse = {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user: User
}
