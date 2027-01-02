<script setup lang="ts">
import { parseAuthChallenge, type AuthChallenge } from '@/features/drives/challenge'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import ActionMenu from '@/components/ActionMenu.vue'
import { useBackStep } from '@/router/mobileBack'

import CapacityAccountCard from '@/features/drives/CapacityAccountCard.vue'
import DriveAccountDrawer from '@/features/drives/DriveAccountDrawer.vue'
import {
  createDriveAccount,
  deleteDriveAccount,
  fetchDriveAccounts,
  fetchDriveTypes,
  probeDriveAccount,
  refreshDriveAccountProfiles,
  setDriveAccountDefault,
  setDriveAccountStatus,
  signInDriveAccount,
  updateDriveAccount,
} from '@/features/drives/api'
import { DRIVE_ACCOUNT_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import PageHeading from '@/components/PageHeading.vue'
import CloudStats from '@/components/CloudStats.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import { useOverview } from '@/layouts/overview'
import type { ConfigFieldItem } from '@/types/configField'
import type { DriveAccountItem, DriveTypeItem } from '@/features/drives/types'
import ProbeScheduler from './ProbeScheduler.vue'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(DRIVE_ACCOUNT_WRITE))
const router = useRouter()

const loading = ref(false)
const submitting = ref(false)
const refreshing = ref(false)
const accounts = ref<DriveAccountItem[]>([])
const driveTypes = ref<DriveTypeItem[]>([])
const drawerVisible = ref(false)
const currentAccount = ref<DriveAccountItem | null>(null)
const { setAccounts } = useOverview()
const probeVisible = ref(false)
const filtersOpen = ref(false)
useBackStep(() => filtersOpen.value, () => { filtersOpen.value = false })

const deleteDialog = reactive({
  visible: false,
  deleting: false,
  row: null as DriveAccountItem | null,
})

const createdDialog = reactive({
  visible: false,
  accountId: 0,
  name: '',
  driveType: '',
  driveName: '',
  enabled: true,
  isDefault: false,
})

const filters = reactive({
  keyword: '',
  drive_type: '',
  status: 'all',
  warnings_only: false,
})

async function gotoAuth(challenge: AuthChallenge) {
  await router.push({
    name: 'DriveAccountAuth',
    params: { accountId: String(challenge.account_id) },
    query: { session_id: challenge.session_id, method: challenge.method },
  })
}

function getDriveTypeMeta(code: string) {
  return driveTypes.value.find((item) => item.code === code) || null
}

function hasAnyConfigValue(configData: Record<string, any>, fields: ConfigFieldItem[]) {
  return fields.some((field) => {
    const value = configData[field.key]
    if (typeof value === 'boolean') return value
    if (typeof value === 'number') return !Number.isNaN(value)
    return String(value ?? '').trim() !== ''
  })
}

const filteredAccounts = computed(() =>
  accounts.value.filter((item) => {
    const matchesKeyword = !filters.keyword || [item.name, item.profile?.nickname, item.profile?.username].some((value) =>
      String(value || '')
        .toLowerCase()
        .includes(filters.keyword.toLowerCase()),
    )
    const matchesDrive = !filters.drive_type || item.drive_type === filters.drive_type
    const matchesStatus =
      filters.status === 'all' ||
      (filters.status === 'enabled' && item.enabled) ||
      (filters.status === 'disabled' && !item.enabled)
    const isWarning = (item.usage_ratio || 0) >= item.capacity_warning_threshold / 100
    const matchesWarning = !filters.warnings_only || isWarning
    return matchesKeyword && matchesDrive && matchesStatus && matchesWarning
  }),
)

const stats = computed(() => [
  { label: '已启用', icon: 'check', value: accounts.value.filter(item => item.enabled).length, unit: '个' },
  { label: '默认账号', icon: 'cloud', value: accounts.value.filter(item => item.is_default).length, unit: '个' },
  { label: '容量预警', icon: 'alert', value: accounts.value.filter(item => (item.usage_ratio || 0) >= item.capacity_warning_threshold / 100).length, unit: '个' },
])
const hasFilters = computed(() => filters.status !== 'all' || filters.drive_type || filters.warnings_only)
function resetFilters() {
  Object.assign(filters, { keyword: '', drive_type: '', status: 'all', warnings_only: false })
}

async function loadData() {
  loading.value = true
  try {
    const [accountData, driveTypeData] = await Promise.all([fetchDriveAccounts(), fetchDriveTypes()])
    accounts.value = accountData
    setAccounts(accountData)
    driveTypes.value = driveTypeData
  } finally {
    loading.value = false
  }
}

function openCreateDrawer() {
  currentAccount.value = null
  drawerVisible.value = true
}

function openEditDrawer(row: DriveAccountItem) {
  currentAccount.value = row
  drawerVisible.value = true
}

async function submitForm(payload: {
  name: string
  drive_type: string
  config: Record<string, any>
  enabled: boolean
  is_default: boolean
  capacity_warning_threshold: number
}) {
  const fields = getDriveTypeMeta(payload.drive_type)?.config_fields || []
  if (!currentAccount.value && !hasAnyConfigValue(payload.config, fields)) {
    ElMessage.warning('请填写当前网盘所需的登录参数')
    return
  }

  submitting.value = true
  try {
    if (currentAccount.value) {
      await updateDriveAccount(currentAccount.value.id, payload)
      ElMessage.success('账号已更新')
    } else {
      const created = await createDriveAccount(payload)
      try {
        await probeDriveAccount(created.id, { silentToast: true })
      } catch (e) {
        const challenge = parseAuthChallenge(e)
        if (challenge) {
          drawerVisible.value = false
          await loadData()
          ElMessage.info('该账号需要二次认证，请继续完成验证')
          await gotoAuth(challenge)
          return
        }
        throw e
      }
      const meta = getDriveTypeMeta(payload.drive_type)
      createdDialog.accountId = created.id
      createdDialog.name = payload.name
      createdDialog.driveType = payload.drive_type
      createdDialog.driveName = meta?.drive_name || payload.drive_type
      createdDialog.enabled = Boolean(payload.enabled)
      createdDialog.isDefault = Boolean(payload.is_default)
      createdDialog.visible = true
    }
    drawerVisible.value = false
    await loadData()
  } finally {
    submitting.value = false
  }
}

async function handleToggle(row: DriveAccountItem, enabled: boolean) {
  try {
    await setDriveAccountStatus(row.id, enabled)
    ElMessage.success('状态已更新')
  } catch (e) {
    const challenge = parseAuthChallenge(e)
    if (challenge) {
      ElMessage.info('该账号需要二次认证，请继续完成验证')
      await gotoAuth(challenge)
      return
    }
    throw e
  } finally {
    await loadData()
  }
}

async function handleSetDefault(row: DriveAccountItem) {
  await setDriveAccountDefault(row.id)
  ElMessage.success('默认账号已更新')
  await loadData()
}

async function handleProbe(row: DriveAccountItem) {
  try {
    await probeDriveAccount(row.id, { silentToast: true })
    ElMessage.success('账号已探测并刷新快照')
    await loadData()
  } catch (e) {
    const challenge = parseAuthChallenge(e)
    if (challenge) {
      ElMessage.info('该账号需要二次认证，请继续完成验证')
      await gotoAuth(challenge)
      return
    }
    throw e
  }
}

async function handleSignIn(row: DriveAccountItem) {
  const result = await signInDriveAccount(row.id)
  const message = result?.message ?? ''
  if (message) {
    ElMessage.success(String(message))
  } else {
    ElMessage.success('签到成功')
  }
}

function openDeleteDialog(row: DriveAccountItem) {
  if (!canWrite.value) return
  deleteDialog.row = row
  deleteDialog.visible = true
}

function closeDeleteDialog() {
  if (deleteDialog.deleting) return
  deleteDialog.visible = false
  deleteDialog.row = null
}

async function confirmDelete() {
  if (!canWrite.value) return
  const row = deleteDialog.row
  if (!row) return

  deleteDialog.deleting = true
  try {
    await deleteDriveAccount(row.id)
    ElMessage.success('账号已删除')
    deleteDialog.visible = false
    deleteDialog.row = null
    await loadData()
  } finally {
    deleteDialog.deleting = false
  }
}

async function handleRefreshProfiles() {
  refreshing.value = true
  try {
    await refreshDriveAccountProfiles()
    ElMessage.success('全部账号容量快照已刷新')
    await loadData()
  } finally {
    refreshing.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <div class="shell-page">
    <PageHeading title="网盘账号" :count="accounts.length">
      <template #actions>
        <el-button aria-label="自动探测与签到" @click="probeVisible = true"><CloudIcon name="time" :size="17" /><span class="action-label">自动探测与签到</span></el-button>
        <el-button v-if="canWrite" aria-label="刷新全部容量" :loading="refreshing" @click="handleRefreshProfiles">
          <CloudIcon v-if="!refreshing" name="sync" :size="17" /><span class="action-label">刷新全部容量</span>
        </el-button>
        <el-button v-if="canWrite" aria-label="新增账号" type="primary" @click="openCreateDrawer"><CloudIcon name="plus" /><span class="action-label">新增账号</span></el-button>
      </template>
    </PageHeading>
    <CloudStats :items="stats" />
    <section class="drive-tools">
      <el-input v-model="filters.keyword" clearable placeholder="搜索账号名或昵称" class="drive-search">
        <template #prefix><CloudIcon name="search" :size="16" /></template>
      </el-input>
      <button class="icon-button narrow-filter" :class="{ active: filtersOpen || hasFilters }" type="button" aria-label="筛选账号" :aria-expanded="filtersOpen" @click="filtersOpen = !filtersOpen"><CloudIcon name="filter" /></button>
      <div class="drive-filters" :class="{ expanded: filtersOpen }">
        <el-select v-model="filters.drive_type" clearable placeholder="网盘类型">
          <el-option v-for="item in driveTypes" :key="item.code" :label="item.drive_name" :value="item.code" />
        </el-select>
        <el-segmented v-model="filters.status" :options="[{ label: '全部', value: 'all' }, { label: '启用', value: 'enabled' }, { label: '禁用', value: 'disabled' }]" />
        <el-switch v-model="filters.warnings_only" active-text="仅看预警" />
        <el-button v-if="hasFilters" text @click="resetFilters">重置</el-button>
      </div>
      <el-button class="list-reload" :loading="loading" @click="loadData">刷新列表</el-button>
    </section>

    <ProbeScheduler v-model="probeVisible" :can-write="canWrite" />

    <section v-if="filteredAccounts.length" class="card-grid">
      <CapacityAccountCard v-for="item in filteredAccounts" :key="item.id" :account="item">
        <template v-if="canWrite" #actions>
          <el-switch :model-value="item.enabled" :aria-label="`${item.enabled ? '禁用' : '启用'} ${item.name}`" @change="handleToggle(item, !item.enabled)" />
          <el-button text size="small" @click="openEditDrawer(item)">编辑</el-button>
          <el-button text size="small" @click="handleProbe(item)">探测</el-button>
          <el-button text size="small" @click="handleSignIn(item)">签到</el-button>
          <ActionMenu placement="bottom-end">
            <button type="button" class="icon-button" :aria-label="`管理 ${item.name}`"><CloudIcon name="more" /></button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-if="!item.is_default" @click="handleSetDefault(item)">设为默认</el-dropdown-item>
                <el-dropdown-item @click="openDeleteDialog(item)"><span class="delete-action">删除账号</span></el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </ActionMenu>
        </template>
      </CapacityAccountCard>
    </section>

    <section v-else class="glass-panel dashboard-section" v-loading="loading">
      <el-empty :description="accounts.length ? '没有符合条件的账号' : '暂无网盘账号'" :image-size="78">
        <el-button v-if="accounts.length" @click="resetFilters">清空筛选</el-button>
      </el-empty>
    </section>

    <DriveAccountDrawer
      v-if="canWrite"
      v-model="drawerVisible"
      :account="currentAccount"
      :drive-types="driveTypes"
      :submitting="submitting"
      @save="submitForm"
    />

    <el-dialog
      v-model="deleteDialog.visible"
      title="删除账号"
      width="560px"
      :close-on-click-modal="false"
      :close-on-press-escape="!deleteDialog.deleting"
      :show-close="!deleteDialog.deleting"
      @close="closeDeleteDialog"
    >
      <div v-if="deleteDialog.row" class="del">
        <el-alert type="warning" show-icon :closable="false" class="del__alert">
          <template #title>删除后不可恢复</template>
          <template #default>
            <div class="del__text">该账号的配置、容量快照与相关状态信息将被永久移除。</div>
          </template>
        </el-alert>

        <el-descriptions :column="1" border>
          <el-descriptions-item label="账号名">{{ deleteDialog.row.name }}</el-descriptions-item>
          <el-descriptions-item label="网盘类型">
            <el-tag>{{ getDriveTypeMeta(deleteDialog.row.drive_type)?.drive_name || deleteDialog.row.drive_type }}</el-tag>
            <span class="del__sub">{{ deleteDialog.row.drive_type }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="deleteDialog.row.enabled ? 'success' : 'info'">{{ deleteDialog.row.enabled ? '启用' : '禁用' }}</el-tag>
            <el-tag v-if="deleteDialog.row.is_default" type="warning" class="del__tag">默认</el-tag>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <template #footer>
        <el-button :disabled="deleteDialog.deleting" @click="closeDeleteDialog">取消</el-button>
        <el-button
          type="danger"
          :loading="deleteDialog.deleting"
          :disabled="!canWrite"
          @click="confirmDelete"
        >
          删除
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="createdDialog.visible"
      width="520px"
      :show-close="false"
      :close-on-click-modal="false"
    >
      <el-result icon="success" title="账号创建成功" sub-title="已自动发起探测，稍后可在卡片上看到容量与状态更新。">
        <template #extra>
          <div class="created__meta">
            <el-descriptions :column="1" border>
              <el-descriptions-item label="账号名">{{ createdDialog.name }}</el-descriptions-item>
              <el-descriptions-item label="网盘类型">
                <el-tag>{{ createdDialog.driveName }}</el-tag>
                <span class="created__sub">{{ createdDialog.driveType }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="状态">
                <el-tag :type="createdDialog.enabled ? 'success' : 'info'">{{ createdDialog.enabled ? '启用' : '禁用' }}</el-tag>
                <el-tag v-if="createdDialog.isDefault" type="warning" class="created__tag">默认</el-tag>
              </el-descriptions-item>
            </el-descriptions>
          </div>
          <div class="created__actions">
            <el-button @click="createdDialog.visible = false">关闭</el-button>
            <el-button type="primary" @click="createdDialog.visible = false; openCreateDrawer()">继续添加</el-button>
          </div>
        </template>
      </el-result>
    </el-dialog>

  </div>
</template>

<style scoped>
.drive-tools, .drive-filters { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.drive-search { flex: 1 1 145px; max-width: 325px; }
.drive-filters .el-select { width: 143px; }
.drive-filters .el-segmented { --el-segmented-bg-color: var(--panel-bg); }
.drive-card :deep(.drive-actions .el-switch) { margin-right: auto; }
.list-reload { margin-inline: auto 0; }
.narrow-filter { display: none; }
.delete-action { color: var(--el-color-danger); }
@media (max-width: 920px) {
  .drive-tools { gap: 7px; }
  .drive-search { max-width: none; }
  .narrow-filter { display: inline-flex; }
  .narrow-filter.active { background: var(--tint); color: var(--accent); }
  .drive-filters { display: none; }
  .drive-filters.expanded { order: 1; flex: 1 1 100%; display: flex; gap: 8px; animation: island-in .18s var(--island-ease); }
  .drive-filters .el-select { width: 128px; }
  .drive-filters .el-segmented { flex: 1 1 146px; }
}
@media (max-width: 359px) {
  .drive-card :deep(.el-button--small) { padding: 5px; }
}
.del__alert {
  margin-bottom: 12px;
}
.del__text {
  color: var(--el-text-color-regular);
}
.del__sub {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.del__tag {
  margin-left: 8px;
}
.created__meta {
  width: 100%;
  margin-top: 12px;
}
.created__sub {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.created__tag {
  margin-left: 8px;
}
.created__actions {
  margin-top: 14px;
  display: flex;
  gap: 10px;
  justify-content: center;
}
</style>
