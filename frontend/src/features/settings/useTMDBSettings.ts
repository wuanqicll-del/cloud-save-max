import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchTMDBConfig, patchTMDBConfig, type TMDBConfig } from './tmdb'

export function useTMDBSettings(access: { canRead?: () => boolean; canWrite: () => boolean }) {
  const tmdbLoading = ref(false)
  const tmdbSaving = ref(false)
  const tmdb = reactive({
    hasApiKey: false,
    apiKeyInput: '',
    language: 'zh-CN',
    posterLanguage: 'zh-CN',
  })

  function applyTMDBConfig(data: TMDBConfig) {
    tmdb.hasApiKey = Boolean(data.has_api_key)
    tmdb.language = String(data.language || 'zh-CN')
    tmdb.posterLanguage = String(data.poster_language || 'zh-CN')
  }

  async function refreshTMDB() {
    if (access.canRead && !access.canRead()) return
    tmdbLoading.value = true
    try {
      applyTMDBConfig(await fetchTMDBConfig())
    } finally {
      tmdbLoading.value = false
    }
  }

  async function saveTMDB() {
    if (!access.canWrite()) return
    tmdbSaving.value = true
    try {
      const payload: Parameters<typeof patchTMDBConfig>[0] = {
        language: tmdb.language ? String(tmdb.language).trim() : null,
        poster_language: tmdb.posterLanguage ? String(tmdb.posterLanguage).trim() : null,
      }
      const apiKey = String(tmdb.apiKeyInput || '').trim()
      if (apiKey) payload.api_key = apiKey
      const data = await patchTMDBConfig(payload)
      tmdb.apiKeyInput = ''
      applyTMDBConfig(data)
      ElMessage.success('已保存')
    } finally {
      tmdbSaving.value = false
    }
  }

  return { tmdbLoading, tmdbSaving, tmdb, refreshTMDB, saveTMDB }
}
