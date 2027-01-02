<script setup lang="ts">
import PageHeading from '@/components/PageHeading.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import '@/styles/management.css'
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { fetchAuditLogs, deleteAllAuditLogs, fetchAuditLogScheduler, updateAuditLogScheduler } from '@/features/audit/api'
import type { AuditLogItem } from '@/features/audit/api'
import { useIsMobile } from '@/composables/useIsMobile'
import { useAuthStore } from '@/stores/auth'
import { AUDIT_WRITE } from '@/constants/permissions'
import { validateCrontab5, validateTimezone, describeCrontab, getNextExecutions } from '@/utils/cron'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(AUDIT_WRITE))

const loading = ref(false)
const items = ref<AuditLogItem[]>([])
const total = ref(0)
const isMobile = useIsMobile()
const activeTab = ref<'logs' | 'scheduler'>('logs')

const query = reactive({
  page: 1,
  page_size: 20,
  q: '',
  action: '',
  success: 'all' as 'all' | 'success' | 'failed',
})

const successParam = computed(() => {
  if (query.success === 'success') return true
  if (query.success === 'failed') return false
  return undefined
})

const scheduler = reactive({
  loading: false,
  saving: false,
  data: {
    enabled: false,
    crontab: '0 3 * * *',
    timezone: 'Asia/Shanghai',
    retention_days: 30,
  },
})

const cronPreviewVisible = ref(false)

async function loadData() {
  loading.value = true
  try {
    const data = await fetchAuditLogs({
      page: query.page,
      page_size: query.page_size,
      q: query.q || undefined,
      action: query.action || undefined,
      success: successParam.value,
    })
    items.value = data.items || []
    total.value = data.total || 0
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  query.q = ''
  query.action = ''
  query.success = 'all'
  query.page = 1
  loadData()
}

async function handleDeleteAll() {
  try {
    await ElMessageBox.confirm('确定删除所有审计日志？此操作不可恢复。', '删除确认', { type: 'warning' })
    await deleteAllAuditLogs()
    ElMessage.success('已删除所有审计日志')
    loadData()
  } catch {}
}

async function loadScheduler() {
  scheduler.loading = true
  try {
    scheduler.data = await fetchAuditLogScheduler()
  } finally {
    scheduler.loading = false
  }
}

async function saveScheduler() {
  if (!canWrite.value || scheduler.saving) return
  const cron = validateCrontab5(scheduler.data.crontab)
  const zone = validateTimezone(scheduler.data.timezone)
  const valid = cron.ok && zone.ok
  if (scheduler.data.enabled && !valid) {
    ElMessage.error(cron.message || zone.message)
    return
  }
  scheduler.saving = true
  try {
    scheduler.data = await updateAuditLogScheduler(valid ? {
      enabled: scheduler.data.enabled,
      crontab: cron.normalized,
      timezone: zone.normalized,
      retention_days: scheduler.data.retention_days,
    } : { enabled: false })
    ElMessage.success(valid ? '已保存' : '已停用，未保存无效的定时设置')
  } finally {
    scheduler.saving = false
  }
}

onMounted(() => {
  loadData()
  loadScheduler()
})
</script>

<template>
  <div class="shell-page">
    <PageHeading title="审计日志" :count="total">
      <template #actions>
        <el-button aria-label="刷新日志" :loading="loading" @click="loadData">
          <CloudIcon v-if="!loading" name="sync" :size="17" /><span class="action-label">刷新</span>
        </el-button>
      </template>
    </PageHeading>

    <el-tabs v-model="activeTab" class="glass-panel manage-tabs manage-panel">
      <el-tab-pane label="日志列表" name="logs">
        <div class="manage-bar">
          <div class="manage-filters">
            <el-input v-model="query.q" clearable placeholder="搜索用户、操作或目标" @keyup.enter="loadData" @clear="loadData">
              <template #prefix><CloudIcon name="search" :size="16" /></template>
            </el-input>
            <el-input v-model="query.action" clearable placeholder="操作名（精确匹配）" @keyup.enter="loadData" @clear="loadData" />
            <el-segmented
              v-model="query.success"
              :options="[
                { label: '全部', value: 'all' },
                { label: '成功', value: 'success' },
                { label: '失败', value: 'failed' },
              ]"
              @change="loadData"
            />
            <div class="manage-actions">
              <el-button type="primary" @click="loadData">查询</el-button>
              <el-button text @click="resetFilters">重置</el-button>
            </div>
          </div>
          <el-button v-if="canWrite" type="danger" plain @click="handleDeleteAll">删除所有日志</el-button>
        </div>

        <div v-if="isMobile" v-loading="loading">
          <details v-for="row in items" :key="row.id" class="manage-row manage-disclosure">
            <summary>
              <div>
                <strong class="manage-name">{{ row.action }}</strong>
                <div class="manage-subtitle">{{ row.actor_username || (row.actor_user_id ? `#${row.actor_user_id}` : '-') }} · {{ row.created_at }}</div>
              </div>
              <el-tag size="small" :type="row.success ? 'success' : 'danger'">{{ row.success ? '成功' : '失败' }}</el-tag>
            </summary>
            <div class="manage-detail">
              <span>目标：{{ row.target_type || '-' }}<template v-if="row.target_id">:{{ row.target_id }}</template></span>
              <span>IP：{{ row.ip || '-' }}</span>
              <span>详情：{{ row.detail || '-' }}</span>
            </div>
          </details>
          <el-empty v-if="!loading && !items.length" description="暂无日志" :image-size="64" />
        </div>
        <el-table v-else :data="items" v-loading="loading" empty-text="暂无日志">
          <el-table-column label="操作与目标" min-width="175">
            <template #default="{ row }">
              <strong class="manage-name">{{ row.action }}</strong>
              <div class="manage-subtitle">{{ row.target_type || '-' }}<template v-if="row.target_id">:{{ row.target_id }}</template></div>
            </template>
          </el-table-column>
          <el-table-column label="操作人" min-width="132">
            <template #default="{ row }">
              <span>{{ row.actor_username || (row.actor_user_id ? `#${row.actor_user_id}` : '-') }}</span>
              <div class="manage-subtitle">{{ row.ip }}</div>
            </template>
          </el-table-column>
          <el-table-column label="结果" width="88">
            <template #default="{ row }">
              <el-tag :type="row.success ? 'success' : 'danger'">{{ row.success ? '成功' : '失败' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="detail" label="详情" min-width="132" show-overflow-tooltip />
          <el-table-column prop="created_at" label="时间" min-width="152" />
        </el-table>

        <div class="manage-pager">
          <el-pagination
            v-model:current-page="query.page"
            v-model:page-size="query.page_size"
            :size="isMobile ? 'small' : 'default'"
            :pager-count="isMobile ? 5 : 7"
            :layout="isMobile ? 'sizes, prev, pager, next' : 'total, sizes, prev, pager, next'"
            :total="total"
            @change="loadData"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="定时清理" name="scheduler">
        <section class="manage-section" v-loading="scheduler.loading">
          <header class="manage-title">
            <span>日志保留策略</span>
            <el-button v-if="canWrite" type="primary" :loading="scheduler.saving" @click="saveScheduler">保存</el-button>
          </header>
          <el-form class="manage-form" label-position="top">
            <el-form-item label="启用定时清理">
              <el-switch v-model="scheduler.data.enabled" />
            </el-form-item>
            <el-form-item label="保留天数">
              <el-input-number v-model="scheduler.data.retention_days" :min="1" :max="3650" />
              <div class="manage-note">自动删除超过保留天数的日志。</div>
            </el-form-item>
            <el-form-item label="Cron 表达式">
              <el-input v-model="scheduler.data.crontab" placeholder="0 3 * * *">
                <template #append><el-button @click="cronPreviewVisible = true">预览</el-button></template>
              </el-input>
              <div class="manage-note">{{ describeCrontab(scheduler.data.crontab) }}</div>
            </el-form-item>
            <el-form-item label="时区">
              <el-input v-model="scheduler.data.timezone" placeholder="Asia/Shanghai" />
            </el-form-item>
          </el-form>
        </section>

        <el-dialog v-model="cronPreviewVisible" title="Cron 执行预览" width="400px">
          <div style="margin-bottom: 12px; color: var(--el-text-color-secondary);">
            表达式: <code>{{ scheduler.data.crontab }}</code>（{{ scheduler.data.timezone }}）
          </div>
          <div style="margin-bottom: 8px; font-weight: 500;">最近 5 次执行时间：</div>
          <ol style="padding-left: 20px; margin: 0;">
            <li v-for="(t, idx) in getNextExecutions(scheduler.data.crontab, 5)" :key="idx" style="line-height: 1.8;">
              {{ t.toLocaleString() }}
            </li>
          </ol>
          <template #footer>
            <el-button @click="cronPreviewVisible = false">关闭</el-button>
          </template>
        </el-dialog>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.manage-disclosure summary > div {
  flex: 1;
}
@media (max-width: 767px) {
  .manage-bar > .el-button {
    margin-left: auto;
  }
  .manage-actions {
    justify-content: flex-end;
  }
  .manage-filters > .el-segmented {
    --el-segmented-padding: 2px;
    font-size: 12px;
  }
}
</style>
