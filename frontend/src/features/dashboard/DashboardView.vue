<script setup lang="ts">
import { useAuthStore } from '@/stores/auth'
import { DRIVE_ACCOUNT_READ, TASK_READ } from '@/constants/permissions'
import CloudStats from '@/components/CloudStats.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import PageHeading from '@/components/PageHeading.vue'
import TaskCover from '@/components/TaskCover.vue'
import DriveMark from '@/components/DriveMark.vue'
import { driveLabel } from '@/features/drives/labels'
import { formatDateTime } from '@/features/drives/capacity'
import { useDramaOverview } from './useDramaOverview'
import CapacityPanel from './CapacityPanel.vue'

const DramaTrend = defineAsyncComponent(() => import('./DramaTrend.vue'))
const auth = useAuthStore()
const hasTasks = computed(() => auth.permissions.includes(TASK_READ))
const hasDrives = computed(() => auth.permissions.includes(DRIVE_ACCOUNT_READ))
const {
  dramaDays, dramaLoading, dramaRefreshing, dramaOverview, handleRefreshDrama, loadDrama,
  activeTaskCount, successRateText, monthSuccessCount, updateProgressText, updateProgressSummary,
  recentSuccesses, titleFromTask, upcomingAiring, trendPoints, failures,
} = useDramaOverview()
const trendVisible = ref(false)
const allFailures = ref(false)
const allUpcoming = ref(false)
const stats = computed(() => [
  { label: '启用追剧', value: dramaOverview.value ? activeTaskCount.value : '—', unit: '部', icon: 'show' },
  { label: '即将播出', value: dramaLoading.value || !dramaOverview.value ? '—' : upcomingAiring.value.length, unit: '部', icon: 'calendar' },
  { label: '本月成功', value: dramaOverview.value ? monthSuccessCount.value : '—', unit: '次', icon: 'check' },
])

function relativeDay(date: string) {
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai' }).format(new Date())
  const days = (Date.parse(date) - Date.parse(today)) / 86400000
  return days === 0 ? '今天' : days === 1 ? '明天' : `${days} 天后`
}

onMounted(() => { if (hasTasks.value) void loadDrama() })
</script>

<template>
  <div class="dashboard">
    <PageHeading title="概览">
      <template v-if="dramaOverview" #meta>
        <span>追剧调度{{ dramaOverview.scheduler.enabled ? '已开启' : '已暂停' }}</span>
        <span v-if="dramaOverview.summary.unknown_schedule_count">{{ dramaOverview.summary.unknown_schedule_count }} 部未设更新日</span>
      </template>
      <template v-if="hasTasks" #actions>
        <el-button aria-label="任务趋势" @click="trendVisible = true"><CloudIcon name="trend" :size="17" /><span>任务趋势</span></el-button>
        <el-button type="primary" :disabled="dramaLoading" :loading="dramaRefreshing" aria-label="刷新追剧数据" @click="handleRefreshDrama">
          <CloudIcon v-if="!dramaRefreshing" name="sync" :size="17" /><span class="action-label">刷新追剧数据</span>
        </el-button>
      </template>
    </PageHeading>
    <template v-if="hasTasks">
      <CloudStats :items="stats" />
      <section class="health glass-panel">
        <div>
          <div class="health-title">执行成功率 <b>{{ successRateText }}</b></div>
          <small v-if="dramaOverview">成功 {{ dramaOverview.summary.execution_success }} · 失败 {{ dramaOverview.summary.execution_failed }}</small>
        </div>
        <el-segmented v-model="dramaDays" :disabled="dramaLoading" size="small" :options="[{ label: '近 7 天', value: 7 }, { label: '近 30 天', value: 30 }]" />
        <div class="health-latest">
          <div class="health-title">已追平比例 <b>{{ updateProgressText }}</b></div>
          <small v-if="updateProgressSummary.linked">追平 {{ updateProgressSummary.latest }} · 落后 {{ updateProgressSummary.behind }} · 未知 {{ updateProgressSummary.unknown }}</small>
          <small v-else>暂无已关联 TMDB 的剧集</small>
        </div>
      </section>
      <div class="updates">
        <section class="glass-panel dashboard-section" v-loading="dramaLoading && !dramaOverview">
          <div class="section-header">
            <h2>最近更新</h2>
            <router-link to="/tasks/drama">追剧任务 <CloudIcon name="chevron" :size="15" /></router-link>
          </div>
          <p v-if="!recentSuccesses.length" class="empty-copy">暂无成功执行记录</p>
          <div v-for="item in recentSuccesses" :key="`${item.task.id}-${item.started_at}`" class="update-row">
            <TaskCover :task="item.task" />
            <div class="update-copy">
              <strong>{{ titleFromTask(item.task) }}</strong>
              <small><DriveMark :type="item.adapter_snapshot.drive_type" :size="14" />{{ item.adapter_snapshot.drive_type ? driveLabel(item.adapter_snapshot.drive_type) : item.task.account_name || '自动' }}</small>
            </div>
            <time>{{ formatDateTime(item.started_at) }}</time>
          </div>
        </section>
        <section class="glass-panel dashboard-section" v-loading="dramaLoading && !upcomingAiring.length">
          <div class="section-header"><h2>即将播出</h2><small>未来 7 天</small></div>
          <p v-if="!upcomingAiring.length" class="empty-copy">暂无已知的播出安排</p>
          <div v-for="item in allUpcoming ? upcomingAiring : upcomingAiring.slice(0, 4)" :key="item.task.id" class="update-row">
            <TaskCover :task="item.task" />
            <div class="update-copy"><strong>{{ titleFromTask(item.task) }}</strong><small>{{ item.episode || item.air_date }}</small></div>
            <time :datetime="item.air_date" :title="item.air_date">{{ relativeDay(item.air_date) }}</time>
          </div>
          <el-button v-if="upcomingAiring.length > 4" text type="primary" @click="allUpcoming = !allUpcoming">{{ allUpcoming ? '收起' : `查看全部 ${upcomingAiring.length} 部` }}</el-button>
        </section>
      </div>
      <section v-if="failures.length" class="glass-panel dashboard-section">
        <div class="section-header">
          <h2>近期失败 <span class="status-pill status-pill--danger">{{ failures.length }}</span></h2>
          <el-button v-if="failures.length > 3" text @click="allFailures = !allFailures">{{ allFailures ? '收起' : '查看全部' }}</el-button>
        </div>
        <div v-for="f in allFailures ? failures : failures.slice(0, 3)" :key="`${f.task_id}-${f.started_at}`" class="update-row">
          <div class="update-copy"><strong>{{ f.taskname }}</strong><small>{{ formatDateTime(f.started_at) }} {{ f.stage }}</small>
            <div v-if="f.message" class="failure-message">{{ f.message }}</div>
          </div>
          <router-link to="/tasks/drama">查看 <CloudIcon name="chevron" :size="15" /></router-link>
        </div>
      </section>
      <el-dialog v-model="trendVisible" :title="`近 ${dramaDays} 天执行趋势`" width="890px" destroy-on-close>
        <DramaTrend :points="trendPoints" />
      </el-dialog>
    </template>
    <CapacityPanel v-if="hasDrives" />
    <section v-if="!hasDrives && !hasTasks" class="glass-panel dashboard-section">
      <h2>{{ auth.user?.username }}</h2><p class="empty-copy">当前账号没有追剧或网盘的查看权限。</p>
    </section>
  </div>
</template>

<style scoped>
.health { display: grid; grid-template-columns: auto 1fr 1fr; gap: 24px; align-items: center; padding: 17px var(--panel-pad); }
.health-title { display: flex; gap: 12px; align-items: center; font-size: 14px; color: var(--regular); }
.health-title b { color: var(--ink); font-size: 22px; letter-spacing: -.5px; }
.health-latest { padding-left: 24px; border-left: 1px solid var(--panel-border); }
.health .el-segmented { justify-self: start; }
.updates { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space); }
.updates .dashboard-section { padding-block: 16px 6px; }
.section-header { margin-bottom: 6px; min-height: 30px; }
h2 { margin: 0; font-size: 17px; }
small, time { color: var(--text-secondary); font-size: 12px; }
a { display: inline-flex; gap: 4px; align-items: center; color: var(--accent); font-size: 13px; }
.update-row { display: flex; gap: 13px; align-items: center; padding: 11px 0; }
.update-row + .update-row { border-top: 1px solid var(--el-border-color-lighter); }
.update-copy { min-width: 0; flex: 1; }
.update-copy strong, .update-copy small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.update-copy strong { font-size: 15px; font-weight: 620; }
.update-copy small { margin-top: 3px; }
.drive-mark { margin-right: 5px; }
.failure-message { color: var(--el-color-danger); overflow-wrap: anywhere; margin-top: 6px; font-size: 13px; }
.empty-copy { margin: 28px 0 32px; text-align: center; font-size: 13px; }
@media (max-width: 767px) {
  .updates { grid-template-columns: 1fr; }
  .updates .dashboard-section { padding-block: 11px 4px; }
  .section-header { margin: 0; }
  .update-row { padding: 8px 0; gap: 10px; }
  .health { grid-template-columns: 1fr auto; padding-block: 10px; gap: 8px; }
  .health-latest { grid-column: 1 / -1; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; padding: 7px 0 0; border: 0; border-top: 1px solid var(--panel-border); }
  .health-title { font-size: 12px; gap: 6px; }
  .health-title b { font-size: 16px; }
  .health small { font-size: 11px; }
  .health .el-segmented :deep(.el-segmented__item) { padding-inline: 6px; }
  h2 { font-size: 16px; }
}
</style>
