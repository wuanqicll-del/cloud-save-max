import { fetchMagicRegex, type MagicRegexRule } from '@/features/settings/magicRegex'
import type { FilterWordRule } from '@/features/settings/filters'
import { fetchTaskTemplateOptions, createTaskTemplate } from '@/features/drama/templates'
import type { TaskTemplate, TemplateDefaults } from '@/features/drama/templates'
import { sizeError } from '@/features/drama/sizes'
import type { DramaEditorProps, DramaForm } from './dramaForm'
import { categoryFromTmdb, replaceSeasonToken } from './tmdb'
import type { useTmdbLink } from './useTmdbLink'

export function useTaskTemplates(
  state: Pick<DramaForm, 'addition' | 'pattern' | 'replace' | 'tmdb_id' | 'tmdb_media_type'>,
  props: Pick<DramaEditorProps, 'modelValue'>,
  tmdb: Pick<ReturnType<typeof useTmdbLink>, 'tmdbLink' | 'ensureTmdbLinkDetail'>,
) {
  const { tmdbLink, ensureTmdbLinkDetail } = tmdb

  const templateList = ref<TaskTemplate[]>([])
  const selectedTemplateId = ref<number | null>(null)
  let templateDefaults: TemplateDefaults | undefined
  let templatesReady: Promise<unknown>
  let templateLoad = 0
  let templateSelection = 0
  const showMissingIssueHint = ref(false)
  const saveTemplateDialogVisible = ref(false)
  const saveTemplateName = ref('')

  const filterRuleOptions = ref<FilterWordRule[]>([])
  let filterRulesLoaded = false

  async function ensureFilterRules() {
    if (filterRulesLoaded) return
    try {
      const { fetchFilterRules } = await import('@/features/settings/filters')
      filterRuleOptions.value = await fetchFilterRules()
    } catch { /* ignore */ }
    filterRulesLoaded = true
  }

  function onFilterRuleChange(name: string) {
    const rule = filterRuleOptions.value.find((r) => r.name === name)
    state.addition.filter_words = rule ? rule.keywords : ''
  }

  const magicRegex = reactive({
    loading: false,
    selectedKey: '' as string,
    rules: [] as MagicRegexRule[],
  })

  const activeMagicRule = computed(() => {
    const key = String(state.pattern || '').trim()
    if (!key) return null
    return magicRegex.rules.find((r) => r.key === key) || null
  })

  async function refreshMagicRegex() {
    if (magicRegex.loading) return
    if (magicRegex.rules.length) return
    magicRegex.loading = true
    try {
      const data = await fetchMagicRegex()
      magicRegex.rules = data.rules || []
    } finally {
      magicRegex.loading = false
    }
  }

  async function applyMagicRule(key: string) {
    const rule = magicRegex.rules.find((r) => r.key === key)
    if (!rule) return
    state.pattern = rule.pattern
    state.replace = rule.replace
    if (state.tmdb_id && state.tmdb_media_type === 'tv' && state.replace && String(state.replace).includes('{SXX}')) {
      await ensureTmdbLinkDetail(Number(state.tmdb_id))
      const detail = tmdbLink.detailsById[Number(state.tmdb_id)]
      replaceSeasonToken(state, detail)
    }
  }

  function resetTemplates() {
    templateSelection++
    showMissingIssueHint.value = false
    selectedTemplateId.value = null
    magicRegex.selectedKey = ''
  }

  function loadTemplates() {
    templatesReady = Promise.allSettled([loadTemplateList(), refreshMagicRegex()])
  }

  // Capture the selection before awaiting TMDB, so manual changes always win.
  function prepareDefaultTemplate(source: 'preset' | 'link') {
    if (source === 'link') {
      templateSelection++
      showMissingIssueHint.value = false
    }
    const selection = templateSelection
    return (id: number, detail: any) => selectDefaultTemplate(id, detail, selection)
  }

  async function loadTemplateList() {
    const request = ++templateLoad
    templateDefaults = undefined
    try {
      const options = await fetchTaskTemplateOptions()
      if (request !== templateLoad) return
      templateList.value = options.templates
      templateDefaults = options.defaults
    } catch {}
  }

  async function selectDefaultTemplate(id: number, detail: any, selection: number) {
    if (!Array.isArray(detail?.genres) || !detail.genres.length) return
    const category = categoryFromTmdb('tv', detail)
    if (category !== '电视剧' && category !== '综艺') return
    await templatesReady
    if (selection !== templateSelection || !props.modelValue || state.tmdb_media_type !== 'tv' || Number(state.tmdb_id) !== id) return
    showMissingIssueHint.value = category === '综艺' && detail.has_episode_issue === false
    if (showMissingIssueHint.value) tmdbLink.detailsById[id] = detail
    const templateId = templateDefaults?.[category]
    if (templateId) {
      selectedTemplateId.value = templateId
      applyTemplate(templateId)
    }
    if (showMissingIssueHint.value) {
      state.addition.rename_mode = ''
      if (magicRegex.rules.some(rule => rule.key === '$SHOW_PLUS')) {
        magicRegex.selectedKey = '$SHOW_PLUS'
        await applyMagicRule('$SHOW_PLUS')
      } else {
        ElMessage.warning('未加载到综艺单期命名规则，请手动确认命名设置')
      }
    }
  }

  function applyTemplate(id: number | null) {
    templateSelection++
    if (!id) return
    const template = templateList.value.find(t => t.id === id)
    if (!template) return
    const config = template.config || {}
    if (config.search_filter !== undefined) state.addition.search_filter = config.search_filter
    if (config.search_exclude !== undefined) state.addition.search_exclude = config.search_exclude
    if (config.folder_filter !== undefined) state.addition.folder_filter = config.folder_filter
    if (config.folder_exclude !== undefined) state.addition.folder_exclude = config.folder_exclude
    if (config.folder_priority !== undefined) state.addition.folder_priority = config.folder_priority
    if (config.folder_priority_mode !== undefined) state.addition.folder_priority_mode = config.folder_priority_mode
    if (config.auto_update_file_min_date !== undefined) state.addition.auto_update_file_min_date = config.auto_update_file_min_date
    if (config.file_filter !== undefined) state.addition.file_filter = config.file_filter
    if (config.min_size !== undefined) state.addition.min_size = config.min_size
    if (config.search_filter_mode !== undefined) state.addition.search_filter_mode = config.search_filter_mode
    if (config.search_exclude_mode !== undefined) state.addition.search_exclude_mode = config.search_exclude_mode
    if (config.folder_filter_mode !== undefined) state.addition.folder_filter_mode = config.folder_filter_mode
    if (config.folder_exclude_mode !== undefined) state.addition.folder_exclude_mode = config.folder_exclude_mode
    if (config.file_filter_mode !== undefined) state.addition.file_filter_mode = config.file_filter_mode
    if (config.filter_rule_name) {
      state.addition.filter_rule_name = config.filter_rule_name
      ensureFilterRules().then(() => onFilterRuleChange(config.filter_rule_name))
    } else if (config.filter_words !== undefined) {
      state.addition.filter_words = config.filter_words
    }
    if (config.rename_mode !== undefined) state.addition.rename_mode = String(config.rename_mode || '')
    if (config.pattern !== undefined) {
      if (config.pattern.startsWith('$')) {
        magicRegex.selectedKey = config.pattern
        applyMagicRule(config.pattern)
      } else {
        magicRegex.selectedKey = ''
        state.pattern = config.pattern
        if (config.replace !== undefined) state.replace = config.replace
      }
    } else if (config.replace !== undefined) {
      state.replace = config.replace
    }
    ElMessage.success(`已应用模板：${template.name}`)
  }

  function openSaveTemplate() {
    saveTemplateName.value = ''
    saveTemplateDialogVisible.value = true
  }

  async function submitSaveTemplate() {
    if (!saveTemplateName.value.trim()) return ElMessage.warning('请输入模板名称')
    const error = sizeError(state.addition.min_size)
    if (error) return ElMessage.warning(error)
    const config: Record<string, any> = {}
    if (state.addition.search_filter) config.search_filter = state.addition.search_filter
    if (state.addition.search_exclude) config.search_exclude = state.addition.search_exclude
    if (state.addition.folder_filter) config.folder_filter = state.addition.folder_filter
    if (state.addition.folder_exclude) config.folder_exclude = state.addition.folder_exclude
    if (state.addition.folder_priority) config.folder_priority = state.addition.folder_priority
    if (state.addition.folder_priority_mode) config.folder_priority_mode = state.addition.folder_priority_mode
    if (state.addition.auto_update_file_min_date) config.auto_update_file_min_date = state.addition.auto_update_file_min_date
    if (state.addition.filter_rule_name) {
      config.filter_rule_name = state.addition.filter_rule_name
    } else if (state.addition.filter_words) {
      config.filter_words = state.addition.filter_words
    }
    if (state.addition.file_filter) config.file_filter = state.addition.file_filter
    if (state.addition.min_size) config.min_size = state.addition.min_size
    config.rename_mode = state.addition.rename_mode === 'tmdb_rename' ? 'tmdb_rename' : ''
    if (magicRegex.selectedKey) {
      config.pattern = magicRegex.selectedKey
    } else if (state.pattern) {
      config.pattern = state.pattern
    }
    if (state.replace) config.replace = state.replace
    if (state.addition.search_filter_mode) config.search_filter_mode = state.addition.search_filter_mode
    if (state.addition.search_exclude_mode) config.search_exclude_mode = state.addition.search_exclude_mode
    if (state.addition.folder_filter_mode) config.folder_filter_mode = state.addition.folder_filter_mode
    if (state.addition.folder_exclude_mode) config.folder_exclude_mode = state.addition.folder_exclude_mode
    if (state.addition.file_filter_mode) config.file_filter_mode = state.addition.file_filter_mode
    try {
      await createTaskTemplate({ name: saveTemplateName.value.trim(), config })
      ElMessage.success('模板已保存')
      saveTemplateDialogVisible.value = false
      await loadTemplateList()
    } catch (e: any) {
      ElMessage.error(e?.message || '保存失败')
    }
  }

  return {
    templateList, selectedTemplateId, loadTemplates, resetTemplates, prepareDefaultTemplate, applyTemplate,
    saveTemplateDialogVisible, saveTemplateName, openSaveTemplate, submitSaveTemplate, showMissingIssueHint,
    rules: reactive({
      filterRuleOptions, ensureFilterRules, onFilterRuleChange, showMissingIssueHint,
      magicRegex, activeMagicRule, applyMagicRule,
    }),
  }
}
