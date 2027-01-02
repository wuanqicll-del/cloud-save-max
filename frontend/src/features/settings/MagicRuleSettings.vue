<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteMagicRegexRule, fetchMagicRegexRules, upsertMagicRegexRule } from '@/features/settings/magicRegex'
import type { MagicRegexRuleSetting } from '@/features/settings/magicRegex'

const props = defineProps<{ canWrite: boolean }>()

const loading = ref(false)
const rules = ref<MagicRegexRuleSetting[]>([])
const variables = ref<Record<string, string>>({})

const builtinKeySet = computed(() => new Set(rules.value.filter((r) => r.built_in).map((r) => r.key)))
const currentIsBuiltinKey = computed(() => builtinKeySet.value.has(normalizeKey(dialog.form.key)))

const dialog = reactive({
  visible: false,
  submitting: false,
  isEdit: false,
  keyLocked: false,
  form: {
    key: '',
    label: '' as string | null,
    enabled: true,
    pattern: '',
    replace: '',
  },
})

function normalizeKey(key: string) {
  return String(key || '').trim()
}

function isValidKey(key: string) {
  const value = normalizeKey(key)
  return value.startsWith('$') && !value.includes(' ') && value.length <= 64
}

async function refresh() {
  loading.value = true
  try {
    const data = await fetchMagicRegexRules()
    rules.value = data.rules || []
    variables.value = data.variables || {}
  } finally {
    loading.value = false
  }
}

function openCreate() {
  dialog.visible = true
  dialog.submitting = false
  dialog.isEdit = false
  dialog.keyLocked = false
  dialog.form.key = '$'
  dialog.form.label = null
  dialog.form.enabled = true
  dialog.form.pattern = ''
  dialog.form.replace = ''
}

function openEdit(rule: MagicRegexRuleSetting) {
  dialog.visible = true
  dialog.submitting = false
  dialog.isEdit = true
  dialog.keyLocked = true
  dialog.form.key = rule.key
  dialog.form.label = rule.label ?? null
  dialog.form.enabled = Boolean(rule.enabled)
  dialog.form.pattern = rule.pattern || ''
  dialog.form.replace = rule.replace || ''
}

async function submit() {
  const key = normalizeKey(dialog.form.key)
  if (!isValidKey(key)) {
    ElMessage.warning('key 必须以 $ 开头，且不能包含空格（最长 64）')
    return
  }
  if (!dialog.isEdit) {
    if (!String(dialog.form.pattern || '').trim()) {
      ElMessage.warning('新增规则时 pattern 不能为空')
      return
    }
  }
  dialog.submitting = true
  try {
    const data = await upsertMagicRegexRule(key, {
      label: dialog.form.label ? String(dialog.form.label).trim() : null,
      enabled: Boolean(dialog.form.enabled),
      pattern: String(dialog.form.pattern || '').trim() || null,
      replace: String(dialog.form.replace || ''),
    })
    rules.value = data.rules || []
    dialog.visible = false
    ElMessage.success('已保存')
  } finally {
    dialog.submitting = false
  }
}

async function removeRule(rule: MagicRegexRuleSetting) {
  if (!props.canWrite) return
  const title = rule.built_in ? '恢复默认规则' : '删除自定义规则'
  const message = rule.built_in
    ? `将清除对 ${rule.key} 的覆盖配置，恢复为系统默认值。`
    : `将删除 ${rule.key} 规则。`
  try {
    await ElMessageBox.confirm(message, title, { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' })
  } catch {
    return
  }
  const data = await deleteMagicRegexRule(rule.key)
  rules.value = data.rules || []
  ElMessage.success('已更新')
}

const builtinRules = computed(() => rules.value.filter((r) => r.built_in))
const customRules = computed(() => rules.value.filter((r) => !r.built_in))

defineExpose({ load: refresh })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <span>内置规则</span>
      <el-button text :loading="loading" @click="refresh">刷新</el-button>
    </header>
    <div v-loading="loading" class="rule-list">
      <div v-for="row in builtinRules" :key="row.key" class="rule">
        <div class="rule__name">
          <strong class="manage-name">{{ row.label || row.key }}</strong>
          <code v-if="row.label" class="manage-subtitle">{{ row.key }}</code>
        </div>
        <el-tag size="small" :type="row.overridden ? 'warning' : 'info'">{{ row.overridden ? '已覆盖' : '默认' }}</el-tag>
        <div class="manage-actions">
          <el-button link type="primary" :disabled="!canWrite" @click="openEdit(row)">编辑</el-button>
          <el-button link :disabled="!canWrite || !row.overridden" @click="removeRule(row)">恢复默认</el-button>
        </div>
      </div>
      <div v-if="!loading && !builtinRules.length" class="manage-detail">暂无内置规则</div>
    </div>
  </section>

  <section class="manage-section">
    <header class="manage-title">
      <span>自定义规则</span>
      <el-button type="primary" size="small" :disabled="!canWrite" @click="openCreate">新增规则</el-button>
    </header>
    <div v-loading="loading" class="rule-list">
      <div v-for="row in customRules" :key="row.key" class="rule">
        <div class="rule__name">
          <strong class="manage-name">{{ row.label || row.key }}</strong>
          <code v-if="row.label" class="manage-subtitle">{{ row.key }}</code>
        </div>
        <div class="manage-actions">
          <el-button link type="primary" :disabled="!canWrite" @click="openEdit(row)">编辑</el-button>
          <el-button link type="danger" :disabled="!canWrite" @click="removeRule(row)">删除</el-button>
        </div>
      </div>
      <div v-if="!loading && !customRules.length" class="manage-detail">暂无自定义规则</div>
    </div>
    <p class="manage-note">追剧任务的 pattern 填写规则 key（如 $MY_RULE），replace 留空时使用默认替换模板。</p>
  </section>

  <el-dialog v-model="dialog.visible" :title="dialog.isEdit ? '编辑规则' : '新增规则'" width="720px">
    <el-form label-position="top">
      <el-form-item label="key（以 $ 开头）">
        <el-input v-model="dialog.form.key" :disabled="dialog.keyLocked" placeholder="$MY_RULE" />
      </el-form-item>
      <el-form-item label="名称（可选）">
        <el-input v-model="dialog.form.label" placeholder="例如：综艺命名（含日期）" />
      </el-form-item>
      <el-form-item v-if="!dialog.form.key || !String(dialog.form.key).startsWith('$')" label="提示">
        <div class="page__hint">key 必须以 $ 开头。</div>
      </el-form-item>
      <el-form-item v-if="!currentIsBuiltinKey" label="启用">
        <el-switch v-model="dialog.form.enabled" :disabled="!canWrite" />
      </el-form-item>
      <el-form-item label="pattern（正则表达式）">
        <el-input v-model="dialog.form.pattern" type="textarea" :rows="4" placeholder="例如：^(?!.*纯享).*?第\\d+期.*" />
      </el-form-item>
      <el-form-item label="replace（默认替换模板）">
        <el-input v-model="dialog.form.replace" type="textarea" :rows="3" placeholder="{TASKNAME}.{DATE}.第{E}期{PART}.{EXT}" />
        <div v-if="Object.keys(variables).length" class="drawer-form__hint" style="margin-top: 8px">
          <div style="font-weight: 600; margin-bottom: 4px">可用变量：</div>
          <div style="display: flex; flex-wrap: wrap; gap: 4px 12px; font-size: 12px; line-height: 1.8">
            <span v-for="(desc, key) in variables" :key="key"><code>{{ key }}</code> {{ desc }}</span>
          </div>
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialog.visible = false">取消</el-button>
      <el-button type="primary" :loading="dialog.submitting" :disabled="!canWrite" @click="submit">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.rule-list {
  min-height: 26px;
}
.rule {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto 138px;
  align-items: center;
  gap: 12px;
  padding-block: 10px;
}
.rule + .rule {
  border-top: 1px solid var(--panel-border);
}
.rule__name {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 3px 12px;
}
.rule .manage-actions {
  grid-column: 3;
  justify-content: flex-end;
}
.manage-note {
  margin-bottom: 0;
}
@media (max-width: 767px) {
  .rule {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 10px;
  }
  .rule__name {
    display: block;
  }
  .rule .manage-actions {
    grid-row: 1 / span 2;
    grid-column: 2;
    max-width: 114px;
  }
  .rule .el-tag {
    justify-self: start;
  }
}
</style>
