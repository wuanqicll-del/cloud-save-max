<script setup lang="ts">
import { ElMessage } from 'element-plus'
import CapacityAccountCard from '@/features/drives/CapacityAccountCard.vue'
import { formatDateTime } from '@/features/drives/capacity'
import { refreshDriveAccountProfiles } from '@/features/drives/api'
import { useAuthStore } from '@/stores/auth'
import { DRIVE_ACCOUNT_WRITE } from '@/constants/permissions'
import { useOverview } from '@/layouts/overview'
import CloudIcon from '@/components/CloudIcon.vue'
import CapacityHero from './CapacityHero.vue'

const auth = useAuthStore()
const { capacity, capacityLoading, loadCapacity } = useOverview()
const refreshing = ref(false)
const onlyWarnings = ref(false)
const accounts = computed(() => onlyWarnings.value ? capacity.value?.warning_accounts : capacity.value?.accounts)

async function refresh() {
  refreshing.value = true
  try {
    await refreshDriveAccountProfiles()
    await loadCapacity()
    if (!capacity.value?.warning_accounts.length) onlyWarnings.value = false
    ElMessage.success('容量快照已刷新')
  } finally {
    refreshing.value = false
  }
}

onMounted(loadCapacity)
</script>

<template>
  <section class="glass-panel dashboard-section" v-loading="capacityLoading && !capacity">
    <div class="section-header">
      <h2>网盘空间</h2>
      <small v-if="capacity">{{ formatDateTime(capacity.updated_at) }}</small>
      <div class="toolbar__right">
        <el-button v-if="auth.permissions.includes(DRIVE_ACCOUNT_WRITE)" size="small" :loading="refreshing" :disabled="capacityLoading" @click="refresh">
          <CloudIcon v-if="!refreshing" name="sync" :size="14" />刷新容量
        </el-button>
        <router-link to="/extensions/drives">网盘账号 <CloudIcon name="chevron" :size="15" /></router-link>
      </div>
    </div>
    <template v-if="capacity?.accounts.length">
      <CapacityHero :summary="capacity.summary" />
      <div class="account-summary">
        <span>{{ capacity.summary.capacity_account_count }} / {{ capacity.summary.account_count }} 个账号可统计</span>
        <button v-if="capacity.warning_accounts.length" type="button" :aria-pressed="onlyWarnings" @click="onlyWarnings = !onlyWarnings">
          {{ onlyWarnings ? '查看全部' : `仅看预警 ${capacity.warning_accounts.length}` }}
        </button>
      </div>
      <div class="card-grid">
        <CapacityAccountCard v-for="item in accounts" :key="item.id" :account="item" compact />
      </div>
    </template>
    <p v-else-if="!capacityLoading" class="empty-copy">{{ capacity ? '暂无网盘账号' : '暂时无法获取容量' }}</p>
  </section>
</template>

<style scoped>
.section-header { justify-content: start; }
.toolbar__right { margin-left: auto; gap: 16px; }
h2 { font-size: 17px; margin: 0; }
small, .account-summary { font-size: 12px; color: var(--text-secondary); }
a { font-size: 13px; color: var(--accent); }
.account-summary { display: flex; justify-content: space-between; align-items: center; margin-block: 8px 14px; }
.account-summary button { color: var(--el-color-danger); border: 0; background: var(--el-color-danger-light-9); border-radius: 8px; padding: 5px 10px; }
.account-summary button[aria-pressed='true'] { color: var(--accent); background: var(--tint); }
.card-grid { grid-template-columns: repeat(auto-fit, minmax(min(274px, 100%), 1fr)); }
@media (max-width: 767px) {
  h2 { font-size: 16px; }
  small { display: none; }
  .toolbar__right { gap: 8px; }
}
</style>
