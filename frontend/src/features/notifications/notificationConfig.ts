import type { NotificationConfig } from '@/features/notifications/api'
import { channels, type NotifyChannel } from './channels'

export function hasValue(value: unknown) {
  if (typeof value === 'boolean') return value
  if (typeof value === 'number') return !Number.isNaN(value) && value !== 0
  return String(value ?? '').trim() !== ''
}

export function isChannelConfigured(channel: NotifyChannel, config: NotificationConfig['config']) {
  if (channel.id === 'wxpusher') {
    const token = String(config.WXPUSHER_APP_TOKEN ?? '').trim()
    const topicIds = String(config.WXPUSHER_TOPIC_IDS ?? '').trim()
    const uids = String(config.WXPUSHER_UIDS ?? '').trim()
    return Boolean(token) && (Boolean(topicIds) || Boolean(uids))
  }
  return channel.required_keys.every((key) => hasValue(config[key]))
}

function toBool(value: any) {
  if (value === true) return true
  if (value === false) return false
  const text = String(value ?? '').trim().toLowerCase()
  return text === 'true' || text === '1' || text === 'yes' || text === 'on'
}

export function normalizeConfig(payload: NotificationConfig['config']) {
  const data = { ...payload }
  data.HITOKOTO = toBool(data.HITOKOTO)
  if ('SMTP_SSL' in data) {
    data.SMTP_SSL = toBool(data.SMTP_SSL)
  }
  const excludeKeywords = Array.isArray(data.__exclude_keywords) ? data.__exclude_keywords : []
  data.__exclude_keywords_text = excludeKeywords.join('|')
  if (!data.__exclude_mode) data.__exclude_mode = 'any'
  const filterKeywords = Array.isArray(data.__filter_keywords) ? data.__filter_keywords : []
  data.__filter_keywords_text = filterKeywords.join('|')
  if (!data.__filter_mode) data.__filter_mode = 'all'
  return data
}

export function ensureDefaultChannelEnabledMap(config: NotificationConfig['config']) {
  const existing = config.__channel_enabled
  if (existing && typeof existing === 'object' && !Array.isArray(existing)) {
    return
  }
  const payload: Record<string, boolean> = {}
  for (const channel of channels) {
    payload[channel.id] = false
  }
  config.__channel_enabled = payload
}

export function splitKeywords(value: string) {
  return String(value || '').split('|').map((k) => k.trim()).filter(Boolean)
}

export function buildSaveData(config: NotificationConfig['config']) {
  config.__exclude_keywords = splitKeywords(config.__exclude_keywords_text)
  config.__filter_keywords = splitKeywords(config.__filter_keywords_text)
  return Object.fromEntries(Object.entries(config).filter(([key]) => !key.endsWith('_text')))
}
