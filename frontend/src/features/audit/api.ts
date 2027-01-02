import { http } from '@/api/http'

export type AuditLogItem = {
  id: number
  actor_user_id?: number | null
  actor_username?: string | null
  action: string
  target_type?: string | null
  target_id?: string | null
  ip?: string | null
  user_agent?: string | null
  success: boolean
  detail?: string | null
  created_at: string
}

export type AuditLogListResponse = {
  page: number
  page_size: number
  total: number
  items: AuditLogItem[]
}

export async function fetchAuditLogs(params: {
  page: number
  page_size: number
  q?: string
  action?: string
  success?: boolean
}) {
  const { data } = await http.get<AuditLogListResponse>('/audit-logs', { params })
  return data
}

export async function deleteAllAuditLogs() {
  const { data } = await http.delete('/audit-logs')
  return data
}

export async function fetchAuditLogScheduler() {
  const { data } = await http.get('/audit-logs/scheduler')
  return data
}

export async function updateAuditLogScheduler(payload: {
  enabled?: boolean
  crontab?: string
  timezone?: string
  retention_days?: number
}) {
  const { data } = await http.patch('/audit-logs/scheduler', payload)
  return data
}
