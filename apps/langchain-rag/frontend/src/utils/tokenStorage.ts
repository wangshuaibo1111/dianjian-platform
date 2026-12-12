/**
 * Unified token storage.
 * - Default: sessionStorage (cleared when browser closes)
 * - "Remember me" checked: localStorage (persists across sessions)
 */

const REMEMBER_KEY = 'remember_me'
const ACCESS_KEY = 'access_token'
const REFRESH_KEY = 'refresh_token'
const USERNAME_KEY = 'remembered_username'

function storage(): Storage {
  return localStorage.getItem(REMEMBER_KEY) === 'true' ? localStorage : sessionStorage
}

export function isRememberMe(): boolean {
  return localStorage.getItem(REMEMBER_KEY) === 'true'
}

export function getAccessToken(): string | null {
  return storage().getItem(ACCESS_KEY) || localStorage.getItem(ACCESS_KEY)
}

export function getRefreshToken(): string | null {
  return storage().getItem(REFRESH_KEY) || localStorage.getItem(REFRESH_KEY)
}

export function setTokens(access: string, refresh: string, remember: boolean): void {
  // Clear old tokens first
  clearTokens()
  // Set remember flag
  if (remember) {
    localStorage.setItem(REMEMBER_KEY, 'true')
  } else {
    localStorage.removeItem(REMEMBER_KEY)
  }
  // Store tokens in appropriate storage
  storage().setItem(ACCESS_KEY, access)
  storage().setItem(REFRESH_KEY, refresh)
}

export function updateTokens(access: string, refresh: string): void {
  storage().setItem(ACCESS_KEY, access)
  storage().setItem(REFRESH_KEY, refresh)
}

export function clearTokens(): void {
  // Clear from both storages
  for (const s of [localStorage, sessionStorage]) {
    s.removeItem(ACCESS_KEY)
    s.removeItem(REFRESH_KEY)
  }
  localStorage.removeItem(REMEMBER_KEY)
}

export function getRememberedUsername(): string {
  return localStorage.getItem(USERNAME_KEY) || ''
}

export function setRememberedUsername(username: string): void {
  if (username) {
    localStorage.setItem(USERNAME_KEY, username)
  } else {
    localStorage.removeItem(USERNAME_KEY)
  }
}
