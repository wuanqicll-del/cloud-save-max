<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'

import { fetchMagicRegexRules } from '@/features/settings/magicRegex'
import type { FilterWordRule } from './filters'
import { fetchTaskTemplateOptions, createTaskTemplate, updateTaskTemplate, deleteTaskTemplate, setTemplateDefault, templateCategories } from '@/features/drama/templates'
import type { TaskTemplate, TemplateCategory, TemplateDefaults } from '@/features/drama/templates'
import { sizeError, sizeExample, sizeHint } from '@/features/drama/sizes'

defineProps<{ canWrite: boolean }>()

const templates = reactive({
  loading: false,
  list: [] as TaskTemplate[],
  defaults: { 电视剧: null, 综艺: null } as TemplateDefaults,
  saving: null as TemplateCategory | null,
  dialogVisible: false,
  editingId: null as number | null,
  form: {
    name: '',
    config: {} as Record<string, any>,
  },
  magicRegex: {
    selectedKey: '',
    rules: [] as Array<{ key: string; label: string; pattern: string; replace: string }>,
  },
  filterWords: {
    options: [] as FilterWordRule[],
  },
})

const TEMPLATE_FIELDS = [
  { key: 'search_filter', label: '搜索筛选词', type: 'keyword', hint: '搜索结果标题必须包含这些词才会显示，用 | 分隔' },
  { key: 'search_exclude', label: '搜索过滤词', type: 'keyword', hint: '搜索结果标题包含这些词将被过滤，用 | 分隔' },
  { key: 'folder_filter', label: '文件夹筛选', type: 'keyword', hint: '只转存文件夹名称包含这些词的目录，用 | 分隔' },
  { key: 'folder_exclude', label: '文件夹过滤', type: 'keyword', hint: '跳过文件夹名称包含这些词的目录，用 | 分隔' },
  { key: 'folder_priority', label: '文件夹优先级', type: 'keyword', hint: '用 | 分隔。每个分享有匹配时只用匹配目录及其子目录，即使为空也不回退。' },
  { key: 'auto_update_file_min_date', label: '自动更新文件时间过滤', type: 'switch', hint: '追剧进度追上最新集数时自动更新文件时间过滤' },
  { key: 'filter_words', label: '关键词过滤', type: 'filter_words', hint: '转存时过滤掉文件名包含这些关键词的文件' },
  { key: 'file_filter', label: '关键词筛选', type: 'keyword', hint: '只转存文件名包含这些关键词的文件，用 | 分隔' },
  { key: 'min_size', label: '最小文件大小', type: 'text', hint: sizeHint },
]

const keywordModeKeys: Record<string, string> = {
  'search_filter': 'search_filter_mode',
  'search_exclude': 'search_exclude_mode',
  'folder_filter': 'folder_filter_mode',
  'folder_exclude': 'folder_exclude_mode',
  'folder_priority': 'folder_priority_mode',
  'file_filter': 'file_filter_mode',
}

async function loadTemplates() {
  templates.loading = true
  try {
    const options = await fetchTaskTemplateOptions()
    templates.list = options.templates
    templates.defaults = options.defaults
  } finally {
    templates.loading = false
  }
}

async function saveDefault(category: TemplateCategory, id?: number | null) {
  templates.saving = category
  try {
    await setTemplateDefault(category, id ?? null)
    templates.defaults[category] = id ?? null
    ElMessage.success(`${category}默认模板已${id ? '保存' : '清空'}`)
  } catch {
    ElMessage.error('默认模板保存失败')
  } finally {
    templates.saving = null
  }
}

function openTemplateCreate() {
  templates.editingId = null
  templates.form = { name: '', config: { rename_mode: '' } }
  templates.magicRegex.selectedKey = ''
  templates.dialogVisible = true
  loadMagicRegexRules()
  loadFilterWordsOptions()
}

function openTemplateEdit(template: TaskTemplate) {
  templates.editingId = template.id
  templates.form = { name: template.name, config: { ...template.config } }
  templates.form.config.rename_mode = templates.form.config.rename_mode === 'tmdb_rename' ? 'tmdb_rename' : ''
  const patternKey = template.config.pattern || ''
  const filterRuleName = template.config.filter_rule_name || ''
  templates.magicRegex.selectedKey = ''
  templates.dialogVisible = true
  Promise.all([loadMagicRegexRules(), loadFilterWordsOptions()]).then(() => {
    if (patternKey.startsWith('$')) {
      templates.magicRegex.selectedKey = patternKey
      const rule = templates.magicRegex.rules.find(r => r.key === patternKey)
      if (rule) {
        templates.form.config.pattern = rule.pattern || ''
        templates.form.config.replace = rule.replace || ''
      }
    }
    if (filterRuleName) {
      const opt = templates.filterWords.options.find(o => o.name === filterRuleName)
      if (opt) {
        templates.form.config.filter_words = opt.keywords
      }
    }
  })
}

async function loadMagicRegexRules() {
  const data = await fetchMagicRegexRules()
  templates.magicRegex.rules = (data.rules || []).filter((r: any) => r.enabled !== false).map((r: any) => ({
    key: r.key,
    label: r.label || r.key,
    pattern: r.pattern || '',
    replace: r.replace || '',
  }))
}

function applyMagicRule(key: string) {
  if (!key) {
    templates.magicRegex.selectedKey = ''
    templates.form.config.pattern = ''
    templates.form.config.replace = ''
    return
  }
  const rule = templates.magicRegex.rules.find(r => r.key === key)
  if (!rule) return
  templates.magicRegex.selectedKey = key
  templates.form.config.pattern = rule.pattern || ''
  templates.form.config.replace = rule.replace || ''
}

function onFilterRuleSelect(name: string) {
  if (!name) {
    templates.form.config.filter_words = ''
    return
  }
  const opt = templates.filterWords.options.find(o => o.name === name)
  if (opt) {
    templates.form.config.filter_words = opt.keywords
  }
}

async function loadFilterWordsOptions() {
  try {
    const { fetchFilterRules } = await import('./filters')
    const data = await fetchFilterRules()
    templates.filterWords.options = data || []
  } catch {
    templates.filterWords.options = []
  }
}

function toggleKeywordMode(key: string) {
  const modeKey = keywordModeKeys[key]
  if (!modeKey) return

  const currentMode = templates.form.config[modeKey] || ''
  if (key.includes('exclude')) {
    templates.form.config[modeKey] = currentMode === 'all' ? '' : 'all'
  } else {
    templates.form.config[modeKey] = currentMode === 'any' ? '' : 'any'
  }
}

function getKeywordModeLabel(key: string): string {
  const modeKey = keywordModeKeys[key]
  if (!modeKey) return '包含所有'

  const currentMode = templates.form.config[modeKey] || ''
  if (key.includes('exclude')) {
    return currentMode === 'all' ? '包含所有' : '包含任意'
  } else {
    return currentMode === 'any' ? '包含任意' : '包含所有'
  }
}

async function submitTemplate() {
  if (!templates.form.name.trim()) return ElMessage.warning('请输入模板名称')
  const error = sizeError(templates.form.config.min_size)
  if (error) return ElMessage.warning(error)
  // Persist the selected rule key rather than its expanded preview.
  const configToSave = { ...templates.form.config }
  if (templates.magicRegex.selectedKey) {
    configToSave.pattern = templates.magicRegex.selectedKey
  }
  try {
    if (templates.editingId) {
      await updateTaskTemplate(templates.editingId, { name: templates.form.name, config: configToSave })
      ElMessage.success('模板已更新')
    } else {
      await createTaskTemplate({ name: templates.form.name, config: configToSave })
      ElMessage.success('模板已创建')
    }
    templates.dialogVisible = false
    await loadTemplates()
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  }
}

async function removeTemplate(template: TaskTemplate) {
  try {
    await ElMessageBox.confirm(`确定删除模板"${template.name}"？`, '删除模板', { type: 'warning' })
    await deleteTaskTemplate(template.id)
    ElMessage.success('已删除')
    await loadTemplates()
  } catch {}
}

defineExpose({ load: loadTemplates })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <div>任务模板</div>
      <el-button type="primary" size="small" :disabled="!canWrite" @click="openTemplateCreate">新增模板</el-button>
    </header>
    <el-form label-position="top" class="template-defaults">
      <el-form-item v-for="category in templateCategories" :key="category" :label="`${category}默认模板`">
        <el-select
          :model-value="templates.defaults[category]"
          :disabled="!canWrite || templates.loading || !!templates.saving"
          :loading="templates.saving === category"
          clearable
          placeholder="关联 TMDB 时不自动选择"
          @change="saveDefault(category, $event)"
        >
          <el-option v-for="t in templates.list" :key="t.id" :label="t.name" :value="t.id" />
        </el-select>
      </el-form-item>
    </el-form>
    <el-table empty-text="暂无任务模板" :data="templates.list" v-loading="templates.loading">
      <el-table-column prop="name" label="模板名称" />
      <el-table-column label="操作" width="120" align="right">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="!canWrite" @click="openTemplateEdit(row)">编辑</el-button>
          <el-button link type="danger" :disabled="!canWrite" @click="removeTemplate(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </section>

  <el-dialog v-model="templates.dialogVisible" :title="templates.editingId ? '编辑模板' : '新增模板'" width="600px">
    <el-form label-position="top">
      <el-form-item label="模板名称">
        <el-input v-model="templates.form.name" placeholder="例如：4K HDR 追剧模板" />
      </el-form-item>
      <el-divider />
      <el-form-item v-for="field in TEMPLATE_FIELDS" :key="field.key" :label="field.label">
        <template v-if="field.type === 'switch'">
          <el-switch v-model="templates.form.config[field.key]" active-value="1" inactive-value="" />
        </template>
        <template v-else-if="field.type === 'keyword'">
          <el-input v-model="templates.form.config[field.key]" placeholder="可选，用 | 分隔">
            <template #append>
              <el-button @click="toggleKeywordMode(field.key)">
                {{ getKeywordModeLabel(field.key) }}
              </el-button>
            </template>
          </el-input>
        </template>
        <template v-else-if="field.type === 'filter_words'">
          <el-select v-model="templates.form.config.filter_rule_name" placeholder="选择预设规则" style="width: 100%; margin-bottom: 8px" clearable @change="onFilterRuleSelect">
            <el-option v-for="opt in templates.filterWords.options" :key="opt.name" :label="opt.name" :value="opt.name" />
          </el-select>
          <el-input v-model="templates.form.config.filter_words" placeholder="或手动输入关键词" />
        </template>
        <template v-else>
          <el-input v-model="templates.form.config[field.key]" :placeholder="field.key === 'min_size' ? sizeExample : ''" />
        </template>
        <div v-if="field.hint" class="drawer-form__hint">{{ field.hint }}</div>
      </el-form-item>
      <el-divider />
      <div class="drawer-form__section-title">重命名设置</div>
      <el-form-item label="命名模式">
        <el-radio-group v-model="templates.form.config.rename_mode">
          <el-radio-button value="">按规则命名</el-radio-button>
          <el-radio-button value="tmdb_rename">TMDB 重命名</el-radio-button>
        </el-radio-group>
        <div class="drawer-form__hint">
          TMDB 重命名：用 TMDB 最新一季的集表把「第N期 + 上/中/下」对照成集号，需要任务已绑定 TMDB。
          该模式下匹配表达式不生效；替换表达式生效，可用 {TASKNAME}/{SXX}/{S}/{E0}/{E}/{EXT}（季集号取 TMDB）。
        </div>
      </el-form-item>
      <el-form-item label="内置规则（可选）">
        <el-select v-model="templates.magicRegex.selectedKey" style="width: 100%" clearable placeholder="选择内置规则" @change="applyMagicRule">
          <el-option v-for="rule in templates.magicRegex.rules" :key="rule.key" :label="rule.label ? `${rule.label}（${rule.key}）` : rule.key" :value="rule.key" />
        </el-select>
        <div class="drawer-form__hint">自动填入默认匹配和替换表达式，可继续修改。</div>
      </el-form-item>
      <el-form-item label="匹配表达式（pattern）" :class="{ 'form-item--disabled': templates.form.config.rename_mode === 'tmdb_rename' }">
        <el-input v-model="templates.form.config.pattern" placeholder="$TV_REGEX 或正则表达式" :disabled="templates.form.config.rename_mode === 'tmdb_rename'" />
        <div v-if="templates.form.config.rename_mode === 'tmdb_rename'" class="form-item-hint">TMDB 重命名不使用匹配表达式</div>
      </el-form-item>
      <el-form-item label="替换表达式（replace）">
        <el-input v-model="templates.form.config.replace" placeholder="\1E\2.\3" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="templates.dialogVisible = false">取消</el-button>
      <el-button type="primary" :disabled="!canWrite" @click="submitTemplate">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.template-defaults {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
  column-gap: 16px;
}

.form-item--disabled :deep(.el-form-item__label) {
  color: var(--el-text-color-disabled);
}
</style>
