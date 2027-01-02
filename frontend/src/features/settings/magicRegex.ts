import { http } from '@/api/http'

export type MagicRegexRuleSetting = {
  key: string
  label?: string | null
  enabled: boolean
  built_in: boolean
  overridden: boolean
  pattern: string
  replace: string
  default_pattern?: string | null
  default_replace?: string | null
}

export type MagicRegexRuleListResponse = {
  rules: MagicRegexRuleSetting[]
  variables?: Record<string, string>
}

export async function fetchMagicRegexRules() {
  const { data } = await http.get<MagicRegexRuleListResponse>('/magic-regex/rules')
  return data
}

export async function upsertMagicRegexRule(key: string, payload: Partial<{ label: string | null; pattern: string | null; replace: string | null; enabled: boolean }>) {
  const { data } = await http.patch<MagicRegexRuleListResponse>(`/magic-regex/rules/${encodeURIComponent(key)}`, payload)
  return data
}

export async function deleteMagicRegexRule(key: string) {
  const { data } = await http.delete<MagicRegexRuleListResponse>(`/magic-regex/rules/${encodeURIComponent(key)}`)
  return data
}

export type MagicRegexRule = {
  key: string
  label?: string | null
  pattern: string
  replace: string
}

export type MagicRegexResponse = {
  rules: MagicRegexRule[]
}

export async function fetchMagicRegex() {
  const { data } = await http.get<MagicRegexResponse>('/tasks/magic-regex')
  return data
}
