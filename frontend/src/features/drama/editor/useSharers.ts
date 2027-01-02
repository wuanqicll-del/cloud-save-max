import { fetchSharerFilterSettings } from '@/features/settings/filters'

export type SharerCommand = 'prefer' | 'unprefer' | 'block' | 'unblock'

export function useSharers() {
  const previewCacheMinutes = ref(0)
  const sharerFilterConfig = reactive({
    preferred: [] as string[],
    blocked: [] as string[],
  })

  async function loadSharerFilterConfig() {
    try {
      const data = await fetchSharerFilterSettings()
      previewCacheMinutes.value = data.transfer_preview_cache_minutes ?? 10
      sharerFilterConfig.preferred = (data.preferred_sharers || '').split('|').map((s: string) => s.trim()).filter(Boolean)
      sharerFilterConfig.blocked = (data.blocked_sharers || '').split('|').map((s: string) => s.trim()).filter(Boolean)
    } catch { previewCacheMinutes.value = 0 }
  }

  function isSharerPreferred(name: string): boolean {
    return name ? sharerFilterConfig.preferred.includes(name) : false
  }

  function isSharerBlocked(name: string): boolean {
    return name ? sharerFilterConfig.blocked.includes(name) : false
  }

  async function update(name: string, command: SharerCommand) {
    if (!name) return false
    const { updateSharerFilterSettings } = await import('@/features/settings/filters')
    try {
      await loadSharerFilterConfig()
      let preferred = [...sharerFilterConfig.preferred]
      let blocked = [...sharerFilterConfig.blocked]
      if (command === 'prefer') {
        if (!preferred.includes(name)) preferred.push(name)
        blocked = blocked.filter((item) => item !== name)
      } else if (command === 'unprefer') {
        preferred = preferred.filter((item) => item !== name)
      } else if (command === 'block') {
        if (!blocked.includes(name)) blocked.push(name)
        preferred = preferred.filter((item) => item !== name)
      } else {
        blocked = blocked.filter((item) => item !== name)
      }
      await updateSharerFilterSettings({ preferred_sharers: preferred.join('|'), blocked_sharers: blocked.join('|') })
      if (command !== 'unblock') sharerFilterConfig.preferred = preferred
      if (command !== 'unprefer') sharerFilterConfig.blocked = blocked
      const messages = {
        prefer: '已加入优质分享者', unprefer: '已移除优选分享者', block: '已屏蔽分享者', unblock: '已取消屏蔽',
      }
      ElMessage.success(`${messages[command]}：${name}`)
      return true
    } catch {
      ElMessage.error('操作失败')
      return false
    }
  }

  return { loadSharerFilterConfig, previewCacheMinutes, isSharerPreferred, isSharerBlocked, update }
}
