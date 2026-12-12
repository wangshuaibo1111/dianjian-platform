import client from './client'

export interface UserInfo {
  id: number
  username: string
  email: string
  role: string
  is_active: boolean
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  user: UserInfo
}

export async function login(username: string, password: string): Promise<TokenResponse> {
  const { data } = await client.post('/auth/login', { username, password })
  return data
}

export async function register(
  username: string,
  email: string,
  password: string
): Promise<TokenResponse> {
  const { data } = await client.post('/auth/register', { username, email, password })
  return data
}

export async function getMe(): Promise<UserInfo> {
  const { data } = await client.get('/auth/me')
  return data
}

export async function changePassword(oldPassword: string, newPassword: string): Promise<void> {
  await client.put('/auth/change-password', {
    old_password: oldPassword,
    new_password: newPassword,
  })
}
