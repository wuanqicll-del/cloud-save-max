import axios, { type AxiosError } from 'axios'

export type AuthMethod = 'captcha' | 'sms' | 'qrcode'

export type AuthChallenge = {
  account_id: number
  drive_type: string
  method: AuthMethod
  session_id: string
  payload?: Record<string, any>
}

type ApiErrorBody = {
  code?: string
  message?: string
  detail?: string
}

export function parseChallengeFromError(e: unknown): AuthChallenge | null {
  const err = e as AxiosError<ApiErrorBody>
  const detail = err?.response?.data?.detail
  if (!detail || typeof detail !== 'string') return null
  try {
    const parsed = JSON.parse(detail)
    if (!parsed?.session_id || !parsed?.method) return null
    return parsed as AuthChallenge
  } catch {
    return null
  }
}

export function parseAuthChallenge(error: unknown): AuthChallenge | null {
  if (!axios.isAxiosError(error)) return null
  const err = error as AxiosError<ApiErrorBody>
  if (err.response?.status !== 409) return null
  if (err.response?.data?.code !== 'DRIVE_ACCOUNT_AUTH_REQUIRED' && err.response?.data?.code !== 'DRIVE_ACCOUNT_AUTH_PENDING') return null
  return parseChallengeFromError(error)
}
