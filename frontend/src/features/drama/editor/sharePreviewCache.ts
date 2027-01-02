import { watch, type Ref } from 'vue'
import { previewShare, type SharePreviewResponse } from '@/features/search/shares'

type PreviewRequest = Parameters<typeof previewShare>[0]
type Entry = { savedAt: number; data: SharePreviewResponse }

export function useSharePreviewCache(minutes: Ref<number>) {
  const entries = new Map<string, Entry>()
  const pending = new Map<string, Promise<SharePreviewResponse>>()
  watch(minutes, () => entries.clear())

  return (payload: PreviewRequest) => {
    const key = JSON.stringify(payload)
    const hit = entries.get(key)
    if (hit && Date.now() - hit.savedAt < minutes.value * 60_000) return hit.data
    entries.delete(key)
    const running = pending.get(key)
    if (running) return running

    const request = previewShare(payload).then(data => {
      if (minutes.value > 0 && Array.isArray(data.items)) {
        // Only keep display data, never temporary file credentials.
        const items = data.items.map(({ fid_token, ...item }) => item)
        if (entries.size >= 50) entries.delete(entries.keys().next().value!)
        entries.set(key, { savedAt: Date.now(), data: { ...data, items } })
      }
      return data
    }).finally(() => pending.delete(key))
    pending.set(key, request)
    return request
  }
}
