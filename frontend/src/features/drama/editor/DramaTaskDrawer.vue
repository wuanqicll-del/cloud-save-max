<script setup lang="ts">
import { ElCheckboxButton, ElMessageBox } from 'element-plus'
import CloudIcon from '@/components/CloudIcon.vue'
import DriveMark from '@/components/DriveMark.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { driveLabel } from '@/features/drives/labels'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import { sizeError } from '@/features/drama/sizes'
import { normalizeCloud189ShareUrl } from '@/features/drives/cloud189Share'
import AggregateSettings from './AggregateSettings.vue'
import CreateSyncDialog from '@/features/sync/CreateSyncDialog.vue'
import DrivePickerDialog from './DrivePickerDialog.vue'
import SharePreviewDialog from './SharePreviewDialog.vue'
import TaskRules from './TaskRules.vue'
import TaskSearch from './TaskSearch.vue'
import TmdbLinkDialog from './TmdbLinkDialog.vue'
import { clone, createDramaForm, driveTypeForAccountName, loadDramaForm } from './dramaForm'
import type { DramaEditorProps, TaskFormPayload } from './dramaForm'
import { useAggregatePlan } from './useAggregatePlan'
import { useSavePath } from './useSavePath'
import { useSharers } from './useSharers'
import { useSyncLinks } from './useSyncLinks'
import { useTaskTemplates } from './useTaskTemplates'
import { useTmdbLink } from './useTmdbLink'
import { useEditorBack } from '@/plugins/mobileLayers'
import { showTaskNotice } from '../notice'

const props = withDefaults(defineProps<DramaEditorProps>(), {
  task: null,
  submitting: false,
  syncTasks: () => [],
  presetTaskname: '',
  presetTmdb: null,
})

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  save: [payload: TaskFormPayload]
  'sync-created': []
}>()

const state = createDramaForm()
const isEditing = computed(() => Boolean(props.task?.id))
const isTmdbRename = computed(() => state.addition?.rename_mode === 'tmdb_rename')
const hasRenameRule = computed(() => isTmdbRename.value || !!(state.pattern?.trim() && state.replace?.trim()))
const preparingSave = ref(false)
const {
  mainAccounts, resourceAccounts, resourceDrive, unavailableSelectedAccount, unavailableSelectedAccountLabel,
  aggregateRunning, aggregateLocked, legacyAggregate, savedAggregatePlan, canSyncRead, canSyncWrite, drivePathsLocked,
  availableSyncTasks, resetAggregate, changeAggregateMode, validateAggregate, writeAggregateSettings,
  fields: aggregateFields,
} = useAggregatePlan(state, props)
const {
  resetSyncLinks, syncNames, removedSyncTaskUids, stageSyncTask, removeSyncTaskUid, savePendingSyncTasks,
} = useSyncLinks(state, props, availableSyncTasks)
const {
  autoFill, cancelAutoFill, resetSavePath, watchAutoFill, createSaveDir, loadHint, hint,
} = useSavePath(state, props, drivePathsLocked)
const tmdb = useTmdbLink(state, props)
const {
  tmdbLink, ensureTmdbLinkDetail, tmdbBindLabel, applyTmdbAirDatesForPreset, confirmTmdbLink, clearTmdbLink,
  resetSchedule, refreshSchedule, watchSchedule, weekOptions, autoRunweekText, autoRunweekDisabled,
} = tmdb
const {
  templateList, selectedTemplateId, loadTemplates, resetTemplates, prepareDefaultTemplate, applyTemplate,
  saveTemplateDialogVisible, saveTemplateName, openSaveTemplate, submitSaveTemplate, showMissingIssueHint, rules,
} = useTaskTemplates(state, props, tmdb)
const sharers = useSharers()
const searchDrive = computed(() => state.aggregate ? resourceDrive.value : driveTypeForAccountName(props.accounts, state.account_choice))
const searchBox = ref<InstanceType<typeof TaskSearch>>()
const shareDialog = ref<InstanceType<typeof SharePreviewDialog>>()
const syncDialog = ref<InstanceType<typeof CreateSyncDialog>>()
const driveDialog = ref<InstanceType<typeof DrivePickerDialog>>()
const tmdbDialog = ref<InstanceType<typeof TmdbLinkDialog>>()
const isMobile = useIsMobile()
const mainDrive = computed(() => driveTypeForAccountName(props.accounts, state.account_choice))
const runweekSummary = computed(() => {
  if (state.runweek_mode === 'auto') return autoRunweekText.value || '自动识别'
  const days = weekOptions.filter(item => state.runweek.includes(item.value))
  if (days.length === weekOptions.length) return '每天'
  return days.length ? `周${days.map(item => item.label).join('、')}` : '未选星期'
})

function toggleAggregate(enabled: boolean) {
  searchBox.value?.reset(true)
  cancelAutoFill()
  changeAggregateMode(enabled)
}

function changeResourceAccount() {
  searchBox.value?.reset()
  if (state.shareurl && detectDriveTypeByUrl(state.shareurl) !== resourceDrive.value) state.shareurl = ''
}

function syncState() {
  resetTemplates()
  loadDramaForm(state, props)
  resetAggregate()
  resetSyncLinks()
  resetSavePath()
  resetSchedule()
  if (!props.task && String(state.tmdb_media_type || '').toLowerCase() === 'tv' && Number(state.tmdb_id) > 0) {
    void applyTmdbAirDatesForPreset(Number(state.tmdb_id), prepareDefaultTemplate('preset'))
  }
}

watch(
  () => [props.modelValue, props.task, props.plugins, props.syncTasks] as const,
  async ([visible, task], previous) => {
    if (!visible) {
      if (previous?.[0]) searchBox.value?.reset()
      return
    }
    if ((state.aggregate || task?.extra?.aggregate) && previous?.[0] && previous[1] === task) return
    if (!previous?.[0]) {
      loadTemplates()
      void sharers.loadSharerFilterConfig()
    }
    syncState()
    await refreshSchedule()
  },
  { immediate: true, deep: true },
)

// Initial preset hydration should not trigger the manual-edit watchers.
watchSchedule()
watchAutoFill()
useEditorBack(() => props.modelValue, () => ({
  ...state, extra: buildExtraPayload(), removedLinks: removedSyncTaskUids.value,
  runweek: state.runweek_mode === 'auto' ? [] : state.runweek,
}), () => preparingSave.value || props.submitting)

function closeDrawer() {
  searchBox.value?.reset()
  selectedTemplateId.value = null
  emit('update:modelValue', false)
}

function buildExtraPayload() {
  const extra = clone(state.extra || {})
  extra.runweek_mode = state.runweek_mode
  extra.runweek = state.runweek_mode === 'auto' ? [] : clone(state.runweek || [])
  extra.auto_update_shareurl = state.auto_update_shareurl
  delete extra.auto_update_115_shareurl
  writeAggregateSettings(extra)
  return extra
}

function validateBeforeSubmit() {
  const missing: string[] = []
  if (!String(state.taskname || '').trim()) missing.push('任务名称')
  const shareurl = state.shareurl.trim()
  if (!shareurl && !state.auto_update_shareurl) {
    ElMessage.warning('请填写分享链接或开启自动换链。')
    return false
  }
  if (!state.aggregate && !shareurl && !mainAccounts.value.some((item) => item.name === state.account_choice)) {
    missing.push('可用的网盘账号')
  }
  if (!state.savepath.trim()) missing.push(state.aggregate ? '115 保存路径' : '保存路径（savepath）')
  if (state.aggregate) {
    if (!mainAccounts.value.some((item) => item.name === state.account_choice)) missing.push('可用的 115 账号')
    if (!resourceDrive.value) missing.push('可用的资源账号')
    if (!state.quark_savepath.trim()) missing.push('资源盘保存路径')
  }
  if (missing.length) {
    void showTaskNotice(`请先填写：${missing.join('、')}`, '提示', 'warning', '知道了')
    return false
  }
  if (state.aggregate && !validateAggregate(shareurl)) return false
  const error = sizeError(state.addition.min_size)
  if (error) {
    ElMessage.warning(error)
    return false
  }
  return true
}

async function submit() {
  if (preparingSave.value || props.submitting || aggregateRunning.value) return
  if (!validateBeforeSubmit()) return
  preparingSave.value = true
  try {
    await saveTask()
  } finally {
    preparingSave.value = false
  }
}

async function saveTask() {
  if (!state.aggregate && savedAggregatePlan.value) {
    try {
      await ElMessageBox.confirm('关闭后将解除聚合，三个阶段会保留为独立同步任务，文件不变。', '关闭聚合追剧', {
        confirmButtonText: '确认关闭', cancelButtonText: '取消', type: 'warning',
      })
    } catch {
      return
    }
  }
  if (!state.aggregate && !state.auto_update_shareurl && !hasRenameRule.value) {
    try {
      await ElMessageBox.confirm(
        '未设置完整的重命名规则，任务可能无法识别进度或检查集数连贯性。',
        '提示',
        {
          confirmButtonText: '确认',
          cancelButtonText: '取消',
          type: 'warning',
        }
      )
    } catch {
      return
    }
  }

  const account_name = state.account_choice || null
  const normalizedShare = normalizeCloud189ShareUrl(state.shareurl.trim())
  const shareurl = (normalizedShare?.url || state.shareurl).trim()
  if (shareurl !== state.shareurl.trim()) state.shareurl = shareurl

  const pending = canSyncRead.value && canSyncWrite.value && savePendingSyncTasks()
  if (pending && !await pending) return

  // Missing sync access must not turn an unread list into an explicit unlink request.
  const includeLinks = !state.aggregate && canSyncRead.value && canSyncWrite.value
  emit('save', {
    task_type: 'drama',
    taskname: state.taskname.trim(),
    shareurl,
    savepath: drivePathsLocked.value ? props.task?.savepath ?? state.savepath : state.savepath.trim(),
    ...(includeLinks && { sync_task_uids: [...state.sync_task_uids] }),
    ...(isEditing.value && includeLinks && removedSyncTaskUids.value.length > 0 && {
      removed_sync_task_uids: [...removedSyncTaskUids.value],
    }),
    pattern: state.pattern ? String(state.pattern).trim() : null,
    replace: state.replace ? String(state.replace).trim() : null,
    ignore_extension: Boolean(state.ignore_extension),
    account_name,
    tmdb_id: state.tmdb_id ?? null,
    tmdb_media_type: state.tmdb_media_type ?? null,
    enabled: Boolean(state.enabled),
    addition: clone(state.addition || {}),
    extra: buildExtraPayload(),
  })
}
</script>

<template>
  <el-drawer
    :model-value="modelValue" :size="isMobile ? '100%' : '638px'" :show-close="false"
    :close-on-click-modal="!preparingSave" :close-on-press-escape="!preparingSave" @close="closeDrawer"
  >
    <template #header="{ titleId, titleClass }">
      <div :id="titleId" :class="[titleClass, 'editor-title']">
        <CloudIcon name="show" :size="22" />{{ isEditing ? '编辑追剧任务' : '新增追剧任务' }}
      </div>
      <button type="button" class="icon-button" aria-label="关闭" :disabled="preparingSave" @click="closeDrawer"><CloudIcon name="close" /></button>
    </template>
    <el-form
      v-loading="autoFill.loading" :element-loading-text="autoFill.text" element-loading-background="var(--el-mask-color-extra-light)"
      label-position="top" class="drawer-form"
      :disabled="Boolean(submitting) || preparingSave || aggregateRunning || autoFill.loading"
    >
      <section class="drawer-form__section">
        <div class="drawer-form__section-title">
          基础信息
          <div class="section-actions">
            <el-switch v-model="state.enabled" :active-text="state.enabled ? '已启用' : '启用'" aria-label="启用追剧任务" />
          </div>
        </div>
        <div class="switch-setting">
          <span>聚合追剧</span>
          <el-switch v-model="state.aggregate" :disabled="aggregateLocked || (!canSyncWrite && !legacyAggregate)" aria-label="聚合追剧" @change="toggleAggregate(Boolean($event))" />
        </div>
        <div v-if="state.aggregate" class="drawer-form__hint">
          {{ aggregateLocked ? '任务执行中或等待重试，暂不能关闭聚合追剧。' : '按 115 保存进度，只搜索所选资源盘。请先保存，再从追剧任务列表执行。' }}
        </div>
        <div class="drawer-form__columns">
          <el-form-item :label="state.aggregate ? '115 账号' : '使用账号'">
            <el-select v-model="state.account_choice" :disabled="aggregateLocked" style="width: 100%" placeholder="选择网盘账号">
              <template v-if="mainDrive" #prefix><DriveMark :type="mainDrive" :size="17" /></template>
              <el-option v-if="unavailableSelectedAccount" :key="`unavailable-${state.account_choice}`" :label="unavailableSelectedAccountLabel" :value="state.account_choice" disabled />
              <el-option v-for="item in mainAccounts" :key="item.id" :label="`${item.name}（${driveLabel(item.drive_type)}）`" :value="item.name">
                <span class="account-option"><DriveMark :type="item.drive_type" :size="17" />{{ item.name }} · {{ driveLabel(item.drive_type) }}</span>
              </el-option>
            </el-select>
          </el-form-item>
          <el-form-item v-if="state.aggregate" label="资源账号">
            <el-select v-model="state.quark_account_name" :disabled="drivePathsLocked" style="width: 100%" placeholder="请选择资源账号" @change="changeResourceAccount">
              <template v-if="resourceDrive" #prefix><DriveMark :type="resourceDrive" :size="17" /></template>
              <el-option v-if="state.quark_account_name && !resourceDrive" :label="`${state.quark_account_name}（不可用）`" :value="state.quark_account_name" disabled />
              <el-option v-for="item in resourceAccounts" :key="item.id" :label="`${item.name}（${driveLabel(item.drive_type)}）`" :value="item.name">
                <span class="account-option"><DriveMark :type="item.drive_type" :size="17" />{{ item.name }} · {{ driveLabel(item.drive_type) }}</span>
              </el-option>
            </el-select>
            <div v-if="resourceDrive && state.quark_account_name !== props.task?.extra.quark_account_name" class="drawer-form__hint">请核对下载来源是否指向该账号的 OpenList 挂载目录。</div>
          </el-form-item>
          <el-form-item label="使用模板" :class="{ 'span-all': state.aggregate }">
            <el-select v-model="selectedTemplateId" placeholder="选择模板（可选）" clearable style="width: 100%" @change="applyTemplate">
              <el-option v-for="t in templateList" :key="t.id" :label="t.name" :value="t.id" />
            </el-select>
          </el-form-item>
        </div>
        <TaskSearch
          ref="searchBox"
          :visible="modelValue"
          :state="state"
          :drive-type="searchDrive"
          :sharers="sharers"
          @preview="shareDialog?.previewSuggestion($event)"
        />
        <div class="tmdb-binding">
          <span>TMDB</span>
          <span :class="{ linked: state.tmdb_id }">{{ tmdbBindLabel() || '未关联' }}</span>
          <el-button type="primary" text @click="tmdbDialog?.open()">搜索关联</el-button>
          <el-button v-if="state.tmdb_id" type="danger" text @click="clearTmdbLink(); showMissingIssueHint = false">解除关联</el-button>
        </div>
        <el-form-item :label="state.auto_update_shareurl ? '分享链接（可留空）' : '分享链接（必填）'">
          <el-input v-model="state.shareurl" :placeholder="state.auto_update_shareurl ? '留空时自动搜索' : '粘贴网盘分享链接'">
            <template #append>
              <el-button :disabled="!state.shareurl.trim()" @click="shareDialog?.open()">选择文件夹</el-button>
            </template>
          </el-input>
        </el-form-item>
        <div class="switch-setting">
          <span>自动换链</span>
          <el-switch v-model="state.auto_update_shareurl" aria-label="自动换链" />
        </div>
        <div class="drawer-form__hint">
          {{ state.auto_update_shareurl ? '优先使用已有链接，按需自动搜索并写回采用的链接。' : '仅使用填写的分享链接，关闭后不自动搜索。' }}
          <span v-if="state.auto_update_shareurl && !state.aggregate && !hasRenameRule">未设置重命名规则时，文件名需含 S01E01 这样的季集号。</span>
        </div>
      </section>

      <section class="drawer-form__section">
        <div class="drawer-form__section-title"><CloudIcon name="folder" :size="18" />保存设置</div>
        <el-form-item :label="state.aggregate ? '115 保存路径' : '保存路径'">
          <el-input class="save-path" v-model="state.savepath" :disabled="drivePathsLocked" placeholder="/剧集/某电视剧">
            <template #append>
              <el-button :disabled="drivePathsLocked" @click="driveDialog?.open('main')">选择</el-button>
              <span class="action-divider" />
              <el-button :disabled="drivePathsLocked" @click="createSaveDir('main')">新建</el-button>
            </template>
          </el-input>
          <div class="drawer-form__hint">“新建”会立即创建目录，关联同步任务时可直接使用。</div>
        </el-form-item>
        <el-form-item v-if="state.aggregate" label="资源盘保存路径">
          <el-input class="save-path" v-model="state.quark_savepath" :disabled="drivePathsLocked" placeholder="/剧集/某电视剧">
            <template #append>
              <el-button :disabled="drivePathsLocked" @click="driveDialog?.open('quark')">选择</el-button>
              <span class="action-divider" />
              <el-button :disabled="drivePathsLocked" @click="createSaveDir('quark')">新建</el-button>
            </template>
          </el-input>
        </el-form-item>
        <div class="switch-setting">
          <span>忽略后缀判重</span>
          <el-switch v-model="state.ignore_extension" aria-label="忽略后缀判重，关闭后严格判重" />
        </div>
      </section>

      <TaskRules
        :state="state"
        :rules="rules"
        :resource-drive="resourceDrive"
        :has-rename-rule="hasRenameRule"
        :is-tmdb-rename="isTmdbRename"
      />

      <AggregateSettings v-if="state.aggregate" :uids="state.aggregate_sync_uids" :plan="aggregateFields" />
      <details v-else-if="canSyncRead" class="drawer-form__section">
        <summary class="drawer-form__section-title">
          <CloudIcon name="sync" :size="18" />关联同步任务
          <span class="section-summary">{{ state.sync_task_uids.length ? `已关联 ${state.sync_task_uids.length} 个` : '未关联' }}</span>
          <CloudIcon class="section-arrow" name="chevron" :size="16" />
        </summary>
        <div class="linked-tasks">
          <el-tag
            v-for="uid in state.sync_task_uids"
            :key="uid"
            :closable="canSyncWrite"
            :style="uid.startsWith('__pending_') ? { borderStyle: 'dashed', borderColor: 'var(--el-color-warning)', color: 'var(--el-color-warning)' } : {}"
            @close="removeSyncTaskUid(uid)"
          >{{ syncNames.get(uid) || uid }}{{ uid.startsWith('__pending_') ? '（待保存）' : '' }}</el-tag>
          <el-button size="small" bg text :disabled="!canSyncWrite" @click="syncDialog?.open()"><CloudIcon name="plus" :size="15" />新建</el-button>
        </div>
        <div class="drawer-form__hint">追剧任务执行成功后会触发已关联的同步任务执行。</div>
      </details>

      <details class="drawer-form__section">
        <summary class="drawer-form__section-title">
          <CloudIcon name="calendar" :size="18" />更新与时间
          <span class="section-summary">{{ runweekSummary }}</span>
          <CloudIcon class="section-arrow" name="chevron" :size="16" />
        </summary>
        <el-form-item label="运行星期">
          <div class="drawer-form__switch-row">
            <el-radio-group v-model="state.runweek_mode">
              <el-radio-button value="auto" :disabled="autoRunweekDisabled">自动</el-radio-button>
              <el-radio-button value="manual">手动</el-radio-button>
            </el-radio-group>
            <div v-if="state.runweek_mode === 'auto'" class="drawer-form__hint" style="margin: 0">
              <span v-if="!tmdbLink.configured">请先在系统设置配置 TMDB</span>
              <span v-else-if="autoRunweekText">已识别：{{ autoRunweekText }}</span>
              <span v-else>识别中…</span>
            </div>
          </div>
          <el-checkbox-group class="weekdays" v-if="state.runweek_mode === 'manual'" v-model="state.runweek">
            <el-checkbox-button v-for="item in weekOptions" :key="item.value" :value="item.value">{{ item.label }}</el-checkbox-button>
          </el-checkbox-group>
        </el-form-item>
      </details>

      <details class="drawer-form__section">
        <summary class="drawer-form__section-title">
          <CloudIcon name="plugin" :size="18" />插件选项
          <span class="section-summary">{{ plugins.length ? `${plugins.length} 个插件` : '暂无插件' }}</span>
          <CloudIcon class="section-arrow" name="chevron" :size="16" />
        </summary>
        <div v-if="!plugins.length" class="empty-copy">暂无插件。</div>
        <div v-else class="plugin-stack">
          <div v-for="plugin in plugins" :key="plugin.plugin_key" class="plugin-block">
            <div class="plugin-block__title">{{ plugin.plugin_key }}</div>
            <el-form-item v-for="field in (plugin.task_config_fields || []).filter(f => !(plugin.plugin_key === 'auto_unarchive' && f.key === 'auto_clean_zipdir'))" :key="field.key" :label="field.label || field.key">
              <el-switch
                v-if="field.input_type === 'switch'"
                v-model="state.addition[plugin.plugin_key][field.key]"
                active-text="开启"
                inactive-text="关闭"
              />
              <el-input-number v-else-if="field.input_type === 'number'" v-model="state.addition[plugin.plugin_key][field.key]" style="width: 100%" />
              <el-input
                v-else-if="field.input_type === 'textarea'"
                v-model="state.addition[plugin.plugin_key][field.key]"
                type="textarea"
                :rows="field.secret ? 4 : 3"
                :placeholder="field.placeholder || ''"
              />
              <el-input
                v-else
                v-model="state.addition[plugin.plugin_key][field.key]"
                :type="field.input_type === 'password' ? 'password' : 'text'"
                :placeholder="field.placeholder || ''"
                :show-password="field.input_type === 'password'"
              />
              <div v-if="field.description" class="drawer-form__hint">{{ field.description }}</div>
            </el-form-item>
          </div>
        </div>
      </details>
    </el-form>

    <template #footer>
      <div class="drawer-form__footer">
        <el-button text type="primary" :disabled="submitting || preparingSave" @click="openSaveTemplate">保存为模板</el-button>
        <el-button :disabled="preparingSave" @click="closeDrawer">取消</el-button>
        <el-button type="primary" :loading="submitting || preparingSave" :disabled="aggregateRunning" @click="submit">保存</el-button>
      </div>
    </template>

    <TmdbLinkDialog
      ref="tmdbDialog"
      :tmdb-link="tmdbLink"
      :ensure-tmdb-link-detail="ensureTmdbLinkDetail"
      :taskname="state.taskname"
      :media-type="state.tmdb_media_type"
      :is-mobile="isMobile"
      @confirm="confirmTmdbLink(prepareDefaultTemplate('link'))"
    />

    <DrivePickerDialog
      ref="driveDialog"
      :state="state"
      :locked="drivePathsLocked"
      :is-mobile="isMobile"
      :hint="hint"
      :load-hint="loadHint"
    />

    <SharePreviewDialog
      ref="shareDialog"
      :state="state"
      :task-uid="props.task?.task_uid"
      :resource-drive="resourceDrive"
      :is-mobile="isMobile"
      :sharers="sharers"
      @blocked="searchBox?.hideBlockedSuggestions($event)"
      @preferred="(name, preferred) => searchBox?.markPreferred(name, preferred)"
    />

    <CreateSyncDialog ref="syncDialog" :taskname="state.taskname" :can-sync-write="canSyncWrite" @create="stageSyncTask" />

    <el-dialog v-model="saveTemplateDialogVisible" title="保存为模板" width="min(400px, 94vw)" append-to-body>
      <el-form label-position="top">
        <el-form-item label="模板名称">
          <el-input v-model="saveTemplateName" placeholder="例如：4K HDR 追剧模板" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="saveTemplateDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitSaveTemplate">保存</el-button>
      </template>
    </el-dialog>
  </el-drawer>
</template>

<style scoped src="./drawerFields.css"></style>

<style scoped>
.editor-title { display: flex; gap: 10px; align-items: center; color: var(--ink); font-size: 19px; font-weight: 700; }
.editor-title :deep(svg) { color: var(--accent); }
.drawer-form { display: flex; flex-direction: column; min-width: 0; }
.section-actions { margin-left: auto; display: flex; align-items: center; }
.switch-setting, .tmdb-binding { display: flex; align-items: center; font-size: 13px; color: var(--ink); line-height: 1.4; }
.switch-setting { justify-content: space-between; min-height: 32px; }
.switch-setting + .drawer-form__hint { margin: 0 0 9px; }
.tmdb-binding { gap: 8px; flex-wrap: wrap; padding: 5px 8px 5px 12px; border-radius: 9px; background: var(--surface-soft); margin-bottom: 14px; }
.tmdb-binding span:nth-child(2) { margin-right: auto; color: var(--muted); overflow-wrap: anywhere; font-size: 12px; }
.tmdb-binding span.linked { color: var(--accent); }
.tmdb-binding :deep(.el-button) { padding: 6px 4px; margin: 0; font-size: 13px; }
.account-option { display: inline-flex; gap: 7px; align-items: center; }
.save-path :deep(.el-input-group__append) { padding: 0 3px; }
.save-path :deep(.el-input-group__append .el-button) { padding: 0 9px; margin: 0; }
.action-divider { height: 13px; width: 1px; background: var(--el-border-color); }
.linked-tasks { display: flex; gap: 7px; flex-wrap: wrap; }
.linked-tasks :deep(.el-tag) { min-width: 0; max-width: 100%; }
.linked-tasks :deep(.el-tag__content) { overflow: hidden; text-overflow: ellipsis; }
.weekdays { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); margin-top: 12px; width: 100%; }
.weekdays :deep(.el-checkbox-button__inner) { width: 100%; padding-inline: 0; }
.plugin-stack { display: grid; gap: 12px; }
.plugin-block { min-width: 0; padding: 14px; border-radius: 12px; background: var(--surface-soft); }
.plugin-block__title { margin-bottom: 12px; color: var(--accent); font-weight: 600; font-size: 14px; overflow-wrap: anywhere; }
.drawer-form__footer { display: flex; align-items: center; justify-content: flex-end; gap: 10px; width: 100%; }
.drawer-form__footer :deep(.el-button) { margin: 0; }
.drawer-form__footer :deep(.el-button:first-child) { margin-right: auto; padding-inline: 4px; }
.drawer-form__footer :deep(.el-button:last-child) { min-width: 94px; }
@media (max-width: 767px) {
  .editor-title { font-size: 17px; }
  .drawer-form__footer { gap: 7px; }
  .drawer-form__footer :deep(.el-button) { padding-inline: 12px; min-height: 38px; }
  .drawer-form__footer :deep(.el-button:last-child) { min-width: 73px; }
  .tmdb-binding { gap: 3px 7px; }
}
</style>
