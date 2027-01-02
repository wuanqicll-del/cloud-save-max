import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchResourceSearchSources,
  patchResourceSearchSource,
  type ResourceSearchSourceItem,
  type ResourceSearchSourceKey,
} from './resources'

export function useSearchSources(options: {
  mode: 'setup' | 'settings'
  canRead?: () => boolean
  canWrite: () => boolean
}) {
  const isSetup = options.mode === 'setup'
  const sourcesLoading = ref(false)
  const sourceSavingKey = ref<ResourceSearchSourceKey | null>(null)
  const selectedSource = ref<ResourceSearchSourceKey>('pansou')
  const sources = reactive({
    cloudsaver: { enabled: false, server: '', username: '', token: '', passwordInput: '' },
    pansou: { enabled: false, server: '', recheckDelaySeconds: 8 },
  })

  function applySources(list: ResourceSearchSourceItem[]) {
    // Setup resets absent sources; settings keeps their current edits.
    const cs = list.find((item) => item.key === 'cloudsaver')
    if (cs || isSetup) {
      sources.cloudsaver.enabled = Boolean(cs?.enabled)
      sources.cloudsaver.server = String(cs?.server || '')
      sources.cloudsaver.username = String(cs?.username || '')
      sources.cloudsaver.token = String(cs?.token || '')
    }
    const ps = list.find((item) => item.key === 'pansou')
    if (ps || isSetup) {
      sources.pansou.enabled = Boolean(ps?.enabled)
      sources.pansou.server = String(ps?.server || '')
      sources.pansou.recheckDelaySeconds = ps?.recheck_delay_seconds ?? 8
    }
    selectedSource.value = sources.cloudsaver.enabled ? 'cloudsaver' : 'pansou'
  }

  async function refreshSources() {
    if (options.canRead && !options.canRead()) return
    sourcesLoading.value = true
    try {
      const data = await fetchResourceSearchSources()
      applySources(data.sources || [])
    } finally {
      sourcesLoading.value = false
    }
  }

  async function saveSource(key: ResourceSearchSourceKey) {
    if (!options.canWrite()) return
    sourceSavingKey.value = key
    try {
      const source = sources[key]
      const payload: Parameters<typeof patchResourceSearchSource>[1] = {
        enabled: Boolean(source.enabled),
        server: source.server ? String(source.server).trim() : null,
      }
      if (key === 'cloudsaver') {
        const { username, token, passwordInput } = sources.cloudsaver
        payload.username = username ? String(username).trim() : null
        if (isSetup) {
          payload.token = token ? String(token).trim() : null
        } else if (String(passwordInput || '').trim()) {
          payload.password = passwordInput
        }
      } else if (!isSetup) {
        const delay = sources.pansou.recheckDelaySeconds
        if (!Number.isInteger(delay) || delay < 0 || delay > 30) {
          ElMessage.warning('补查等待时间请输入 0 到 30 之间的整数')
          return
        }
        payload.recheck_delay_seconds = delay
      }
      await patchResourceSearchSource(key, payload)
      if (key === 'cloudsaver' && !isSetup) sources.cloudsaver.passwordInput = ''
      ElMessage.success('已保存')
      await refreshSources()
    } finally {
      sourceSavingKey.value = null
    }
  }

  return { sourcesLoading, sourceSavingKey, selectedSource, sources, refreshSources, saveSource }
}
