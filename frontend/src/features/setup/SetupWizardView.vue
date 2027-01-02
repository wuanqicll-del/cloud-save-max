<script setup lang="ts">
import { parseAuthChallenge, type AuthChallenge } from '@/features/drives/challenge'
import { useSearchSources } from '@/features/search/useSearchSources'
import { useTMDBSettings } from '@/features/settings/useTMDBSettings'
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { initAdmin } from '@/features/setup/api'
import {
  createDriveAccount,
  fetchDriveAccounts,
  fetchDriveTypes,
  probeDriveAccount,
  setDriveAccountDefault,
  setDriveAccountStatus,
} from '@/features/drives/api'
import DriveAccountDrawer from '@/features/drives/DriveAccountDrawer.vue'
import NotificationConfigView from '@/features/notifications/NotificationConfigView.vue'
import { useAuthStore } from '@/stores/auth'
import { useSetupStore } from '@/stores/setup'
import CloudBrand from '@/components/CloudBrand.vue'
import { useBackStep } from '@/router/mobileBack'
import type { DriveAccountItem, DriveTypeItem } from '@/features/drives/types'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const setup = useSetupStore()

const activeStep = ref(0)
const backendReady = ref(true)
let statusRetryTimer: number | null = null

async function refreshSetupStatus() {
  if (statusRetryTimer) {
    window.clearTimeout(statusRetryTimer)
    statusRetryTimer = null
  }

  try {
    await setup.refreshStatus(true)
    backendReady.value = true
    if (setup.initialized && !auth.isAuthenticated) {
      router.replace('/login')
      return
    }
    if (!setup.initialized) {
      activeStep.value = 0
    }
  } catch {
    backendReady.value = false
    statusRetryTimer = window.setTimeout(refreshSetupStatus, 1500)
  }
}

const redirectTarget = computed(() => {
  const q = route.query.redirect
  if (!q) return '/'
  return typeof q === 'string' ? q : String(q[0] || '/')
})

const adminForm = reactive({
  username: 'admin',
  email: 'admin@example.com',
  password: '',
  confirmPassword: '',
})
const adminSubmitting = ref(false)

const canSubmitAdmin = computed(() => {
  if (!adminForm.username.trim()) return false
  if (!adminForm.email.trim()) return false
  if (!adminForm.password) return false
  if (adminForm.password !== adminForm.confirmPassword) return false
  return true
})

async function submitAdmin() {
  if (!canSubmitAdmin.value) return
  adminSubmitting.value = true
  try {
    const data = await initAdmin({
      username: adminForm.username.trim(),
      email: adminForm.email.trim(),
      password: adminForm.password,
    })
    await auth.afterLogin(data)
    setup.markInitialized()
    activeStep.value = 1
    ElMessage.success('管理员已创建并登录')
  } finally {
    adminSubmitting.value = false
  }
}

const driveTypes = ref<DriveTypeItem[]>([])
const driveAccounts = ref<DriveAccountItem[]>([])
const driveLoading = ref(false)
const driveDrawerVisible = ref(false)
const driveSubmitting = ref(false)

async function gotoAuth(challenge: AuthChallenge) {
  await router.push({
    name: 'DriveAccountAuth',
    params: { accountId: String(challenge.account_id) },
    query: { session_id: challenge.session_id, method: challenge.method, drive_type: challenge.drive_type },
  })
}

async function loadDriveData() {
  if (!auth.isAuthenticated) return
  driveLoading.value = true
  try {
    const [types, accounts] = await Promise.all([fetchDriveTypes(), fetchDriveAccounts()])
    driveTypes.value = types || []
    driveAccounts.value = accounts || []
  } finally {
    driveLoading.value = false
  }
}

async function handleCreateDrive(payload: {
  name: string
  drive_type: string
  config: Record<string, any>
  enabled: boolean
  is_default: boolean
  capacity_warning_threshold: number
}) {
  driveSubmitting.value = true
  try {
    const wantEnabled = Boolean(payload.enabled)
    const wantDefault = Boolean(payload.is_default)
    const created = await createDriveAccount({
      ...payload,
      enabled: false,
      is_default: false,
    })
    try {
      await probeDriveAccount(created.id)
    } catch (error) {
      const challenge = parseAuthChallenge(error)
      if (challenge) {
        driveDrawerVisible.value = false
        await loadDriveData()
        ElMessage.info('该账号需要二次认证，请继续完成验证')
        await gotoAuth(challenge)
        return
      }
      throw error
    }
    if (wantDefault) {
      await setDriveAccountDefault(created.id)
    }
    if (wantEnabled) {
      await setDriveAccountStatus(created.id, true)
    }
    ElMessage.success('网盘账号已添加')
    driveDrawerVisible.value = false
    await loadDriveData()
  } finally {
    driveSubmitting.value = false
  }
}

function nextStep() {
  activeStep.value = Math.min(activeStep.value + 1, 3)
}

function prevStep() {
  activeStep.value = Math.max(activeStep.value - 1, auth.isAuthenticated ? 1 : 0)
}

useBackStep(() => Math.max(0, activeStep.value - 1), prevStep)

const isAuthenticated = () => auth.isAuthenticated
const serviceAccess = { canRead: isAuthenticated, canWrite: isAuthenticated }
const { sourcesLoading, sourceSavingKey, sources, refreshSources, saveSource } = useSearchSources({
  mode: 'setup',
  ...serviceAccess,
})
const { tmdbLoading, tmdbSaving, tmdb, refreshTMDB, saveTMDB } = useTMDBSettings(serviceAccess)

function finish() {
  router.replace(redirectTarget.value || '/')
}

watch(
  () => activeStep.value,
  async (value) => {
    if (value >= 1) {
      await loadDriveData()
    }
    if (value >= 3) {
      await Promise.all([refreshSources(), refreshTMDB()])
    }
  },
  { immediate: true },
)

onMounted(async () => {
  await refreshSetupStatus()
})

onBeforeUnmount(() => {
  if (statusRetryTimer) {
    window.clearTimeout(statusRetryTimer)
    statusRetryTimer = null
  }
})
</script>

<template>
  <div class="setup">
    <el-card v-if="!backendReady" shadow="never" style="margin-bottom: 18px">
      <template #header>
        <div class="setup__card-title">后端启动中</div>
      </template>
      <div class="setup__sub">正在等待服务与数据库迁移完成，请稍后自动刷新或手动重试。</div>
      <div class="setup__actions" style="justify-content: flex-start">
        <el-button type="primary" @click="refreshSetupStatus">重试</el-button>
      </div>
    </el-card>

    <header class="setup__header">
      <CloudBrand />
      <h1 class="setup__title">初始化向导</h1>
    </header>

    <el-steps :active="activeStep" finish-status="success" align-center style="margin-bottom: 22px">
      <el-step title="管理员" />
      <el-step title="网盘账号" />
      <el-step title="通知" />
      <el-step title="资源搜索" />
    </el-steps>

    <el-card v-show="activeStep === 0" shadow="never">
      <template #header>
        <div class="setup__card-title">1. 设置管理员账号</div>
      </template>
      <el-form label-position="top" class="setup__form">
        <el-form-item label="用户名">
          <el-input v-model="adminForm.username" autocomplete="username" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="adminForm.email" autocomplete="email" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="adminForm.password" type="password" show-password autocomplete="new-password" />
          <div class="setup__hint">至少 8 位且包含特殊字符</div>
        </el-form-item>
        <el-form-item label="确认密码">
          <el-input v-model="adminForm.confirmPassword" type="password" show-password autocomplete="new-password" />
        </el-form-item>
      </el-form>
      <div class="setup__actions">
        <el-button type="primary" :disabled="!canSubmitAdmin" :loading="adminSubmitting" @click="submitAdmin">创建并登录</el-button>
      </div>
    </el-card>

    <el-card v-show="activeStep === 1" shadow="never">
      <template #header>
        <div class="setup__card-title">2. 添加网盘账号（可跳过）</div>
      </template>
      <div class="setup__hint">也可以稍后在「网盘账号」中添加。</div>
      <div class="setup__actions" style="margin-bottom: 12px">
        <el-button type="primary" :disabled="driveTypes.length === 0" @click="driveDrawerVisible = true">新增账号</el-button>
        <el-button :loading="driveLoading" @click="loadDriveData">刷新</el-button>
      </div>
      <el-table :data="driveAccounts" :loading="driveLoading" style="width: 100%">
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column prop="drive_type" label="类型" width="140" />
        <el-table-column prop="runtime_status" label="状态" width="140" />
        <el-table-column prop="is_default" label="默认" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.is_default" type="success">默认</el-tag>
            <el-tag v-else type="info">否</el-tag>
          </template>
        </el-table-column>
      </el-table>
      <div class="setup__actions">
        <el-button v-if="!auth.isAuthenticated" @click="prevStep">上一步</el-button>
        <el-button @click="nextStep">跳过/下一步</el-button>
      </div>

      <DriveAccountDrawer v-model="driveDrawerVisible" :drive-types="driveTypes" :submitting="driveSubmitting" @save="handleCreateDrive" />
    </el-card>

    <el-card v-show="activeStep === 2" shadow="never">
      <template #header>
        <div class="setup__card-title">3. 通知配置（可跳过）</div>
      </template>
      <NotificationConfigView v-if="auth.isAuthenticated" embedded />
      <div class="setup__actions">
        <el-button @click="prevStep">上一步</el-button>
        <el-button @click="nextStep">跳过/下一步</el-button>
      </div>
    </el-card>

    <el-card v-show="activeStep === 3" shadow="never">
      <template #header>
        <div class="setup__card-title">4. 资源搜索 & TMDB（可跳过）</div>
      </template>

      <el-card class="setup__section" shadow="never">
        <template #header>
          <div class="setup__section-title">
            <div>资源搜索</div>
            <el-button text :loading="sourcesLoading" @click="refreshSources">刷新</el-button>
          </div>
        </template>

        <el-card class="setup__subsection" shadow="never">
          <template #header>
            <div class="setup__subsection-title">
              <div>CloudSaver（cloudsaver）</div>
              <el-button size="small" type="primary" :loading="sourceSavingKey === 'cloudsaver'" @click="saveSource('cloudsaver')">保存</el-button>
            </div>
          </template>
          <el-form label-position="top">
            <el-form-item>
              <el-switch v-model="sources.cloudsaver.enabled" active-text="启用" inactive-text="禁用" />
            </el-form-item>
            <el-form-item label="服务地址（可选）">
              <el-input v-model="sources.cloudsaver.server" placeholder="例如：https://xxx" />
            </el-form-item>
            <el-form-item label="用户名（可选）">
              <el-input v-model="sources.cloudsaver.username" />
            </el-form-item>
            <el-form-item label="Token（可选）">
              <el-input v-model="sources.cloudsaver.token" type="password" show-password />
            </el-form-item>
          </el-form>
        </el-card>

        <el-card class="setup__subsection" shadow="never">
          <template #header>
            <div class="setup__subsection-title">
              <div>Pansou（pansou）</div>
              <el-button size="small" type="primary" :loading="sourceSavingKey === 'pansou'" @click="saveSource('pansou')">保存</el-button>
            </div>
          </template>
          <el-form label-position="top">
            <el-form-item>
              <el-switch v-model="sources.pansou.enabled" active-text="启用" inactive-text="禁用" />
            </el-form-item>
            <el-form-item label="服务地址（可选）">
              <el-input v-model="sources.pansou.server" placeholder="例如：https://xxx" />
            </el-form-item>
          </el-form>
        </el-card>
      </el-card>

      <el-card class="setup__section" shadow="never">
        <template #header>
          <div class="setup__section-title">
            <div>TMDB</div>
            <el-button text :loading="tmdbLoading" @click="refreshTMDB">刷新</el-button>
          </div>
        </template>

        <el-form label-position="top">
          <el-form-item label="API Key">
            <el-input v-model="tmdb.apiKeyInput" type="password" show-password placeholder="留空表示不修改" />
            <div class="setup__hint">当前状态：{{ tmdb.hasApiKey ? '已配置' : '未配置' }}</div>
          </el-form-item>
          <el-form-item label="语言">
            <el-input v-model="tmdb.language" placeholder="例如：zh-CN" />
          </el-form-item>
          <el-form-item label="海报语言">
            <el-input v-model="tmdb.posterLanguage" placeholder="例如：zh-CN" />
          </el-form-item>
        </el-form>

        <div class="setup__actions" style="justify-content: flex-start">
          <el-button type="primary" :loading="tmdbSaving" @click="saveTMDB">保存 TMDB</el-button>
        </div>
      </el-card>

      <div class="setup__actions">
        <el-button @click="prevStep">上一步</el-button>
        <el-button @click="finish">完成</el-button>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.setup {
  padding: max(28px, env(safe-area-inset-top)) 16px calc(28px + env(safe-area-inset-bottom));
  max-width: 880px;
  margin: 0 auto;
}

.setup__header {
  display: grid; justify-items: start; align-content: center; gap: 9px;
  padding: 22px 26px; margin-bottom: 24px; border-radius: var(--panel-radius);
  background: linear-gradient(90deg, #191721 12%, transparent 78%), url('@/assets/twilight.svg') right center / cover;
  --ink: #fffaf6; --accent: #ffad74; --tint: #42291ee6;
}

.setup__title {
  margin: 0;
  font-size: 23px;
  font-weight: 700;
  color: var(--ink);
}

.setup__sub {
  margin-top: 6px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.setup__card-title {
  font-weight: 700;
}

.setup__form {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 18px;
}

.setup__actions {
  margin-top: 16px;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
}

.setup__hint {
  margin-top: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.setup__section {
  margin-top: 14px;
  border-radius: 14px;
}

.setup__section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.setup__subsection {
  margin-top: 12px;
  border-radius: 14px;
}

.setup__subsection-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
.setup__section-title, .setup__subsection-title { gap: 8px; flex-wrap: wrap; }
.setup__actions :deep(.el-button + .el-button) { margin: 0; }
@media (max-width: 620px) {
  .setup { padding: max(14px, env(safe-area-inset-top)) 12px 24px; }
  .setup__header { padding: 12px 14px; gap: 4px; margin-bottom: 16px; }
  .setup__title { font-size: 18px; }
  .setup__form { display: block; }
  .setup :deep(.el-step__title) { font-size: 13px; }
  .setup :deep(.el-card__header) { padding: 13px 14px; }
  .setup :deep(.setup__subsection .el-card__body) { padding: 10px; }
}
</style>
