import { http } from '@/api/http'

export type NotificationConfig = {
  enabled: boolean
  config: Record<string, any>
  default_config: Record<string, any>
  updated_at?: string | null
}

export type NotificationChannelResult = {
  channel: string
  ok: boolean
  error?: string | null
}

export type NotificationTestResult = {
  enabled: boolean
  results: NotificationChannelResult[]
}

export async function fetchNotificationConfig() {
  const response = await http.get<NotificationConfig>('/notifications/config')
  return response.data
}

export async function updateNotificationConfig(payload: { enabled?: boolean; config?: Record<string, any> }) {
  const response = await http.patch<NotificationConfig>('/notifications/config', payload)
  return response.data
}

export async function sendNotificationTest(payload: { title: string; content: string; channels?: string[] }) {
  const response = await http.post<NotificationTestResult>('/notifications/test', payload)
  return response.data
}
