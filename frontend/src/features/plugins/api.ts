import { http } from '@/api/http'
import type { ConfigFieldItem } from '@/types/configField'

export type PluginItem = {
  id: number
  plugin_key: string
  module_name: string
  source_type: string
  version?: string | null
  installed: boolean
  discovered_at: string
  enabled: boolean
  priority: number
  runtime_status?: string | null
  last_checked_at?: string | null
  last_error?: string | null
  config: Record<string, any>
  config_fields: ConfigFieldItem[]
  default_task_config: Record<string, any>
  task_config_fields: ConfigFieldItem[]
}

export function orderedActivePlugins(plugins: PluginItem[]) {
  return plugins
    .filter((item) => item.installed && item.enabled)
    .sort((a, b) => {
      const ap = Number(a.priority) || 0
      const bp = Number(b.priority) || 0
      if (ap !== bp) return ap - bp
      return String(a.plugin_key).localeCompare(String(b.plugin_key))
    })
}

export async function fetchPlugins() {
  const { data } = await http.get<PluginItem[]>('/plugins')
  return data
}

export async function refreshPlugins() {
  const { data } = await http.post<PluginItem[]>('/plugins/refresh')
  return data
}

export async function updatePlugin(pluginKey: string, payload: Partial<{ enabled: boolean; priority: number; config: Record<string, any> }>) {
  const { data } = await http.patch<PluginItem>(`/plugins/${pluginKey}`, payload)
  return data
}

export async function fetchSyncPlugins() {
  const { data } = await http.get<PluginItem[]>('/sync-plugins')
  return data
}

export async function refreshSyncPlugins() {
  const { data } = await http.post<PluginItem[]>('/sync-plugins/refresh')
  return data
}

export async function updateSyncPlugin(pluginKey: string, payload: Partial<{ enabled: boolean; priority: number; config: Record<string, any> }>) {
  const { data } = await http.patch<PluginItem>(`/sync-plugins/${pluginKey}`, payload)
  return data
}
