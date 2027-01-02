<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import ActionMenu from '@/components/ActionMenu.vue'
import DriveMark from '@/components/DriveMark.vue'
import TaskCover from '@/components/TaskCover.vue'
import { formatTs } from '@/utils/fileDisplay'
import DramaTaskDetails from './DramaTaskDetails.vue'
import { aggregateProgressText, progressTooltip } from './progress'
import type { DramaEntry } from './useDramaCollection'

const props = defineProps<{
  entry: DramaEntry
  canWrite: boolean
  canRun: boolean
  revision: number
  opening: boolean
  syncing: boolean
}>()
const emit = defineEmits<{
  run: []; edit: []; toggle: []; remove: []; refresh: []; snapshot: []
}>()
const expanded = ref(false)
const task = computed(() => props.entry.task)
const aggregate = computed(() => task.value.aggregate_progress)
const progress = computed(() => props.entry.progress)
const ended = computed(() => task.value.tmdb_media_type === 'tv' && task.value.tmdb_is_ended === true)
const retry = computed(() => !!aggregate.value?.reset_version || props.entry.state.tone === 'error')
const runText = computed(() => props.entry.running ? '正在执行' : retry.value ? '重试' : '执行')
const lastRun = computed(() => task.value.executions?.[0])
const lastRunHint = computed(() => [formatTs(lastRun.value?.started_at), lastRun.value?.message].filter(Boolean).join(' · '))
const progressHint = computed(() => {
  const info = progressTooltip(task.value)
  return info ? `已存：${info.saved} · 已播：${info.latest} · 快照：${info.snapshot}${info.reason ? ` · ${info.reason}` : ''}` : '暂无进度'
})
</script>

<template>
  <article class="drama-item" :class="entry.state.tone">
    <button type="button" class="drama-info" aria-haspopup="dialog" :aria-expanded="expanded"
      :aria-label="`${task.taskname}，${entry.subtitle}，${entry.state.label}，${progressHint}，查看详情`" @click="expanded = true">
      <TaskCover :task="task" class="scene" />
      <span class="task-state" :title="aggregate ? aggregateProgressText(aggregate) : lastRun?.message || ''">
        <i />{{ entry.state.label }}
      </span>
      <span class="card-bottom">
        <span class="card-title">
          <strong :title="task.taskname">{{ task.taskname }}</strong>
          <small v-if="progress.season" class="season">S{{ String(progress.season).padStart(2, '0') }}</small>
          <small v-if="ended" class="ended">完结</small>
        </span>
        <span class="card-info">
          <span class="provider" :title="entry.account"><DriveMark :type="entry.drive" :size="14" /><span>{{ entry.provider }}</span></span>
          <span class="recent" :title="lastRunHint">{{ entry.last.label }}</span>
          <span class="episode-value" :title="progressHint"><b>{{ progress.saved ?? '—' }}</b> / {{ progress.aired ?? '—' }}<span> 集</span></span>
        </span>
        <span class="episode-track"><span :style="{ transform: `scaleX(${progress.percent / 100})` }" /></span>
      </span>
    </button>
    <div v-if="canRun || canWrite" class="drama-actions">
      <button v-if="canRun" type="button" class="icon-button quick-run" :disabled="entry.running"
        :title="runText" :aria-label="`${runText} ${task.taskname}`" @click="emit('run')">
        <CloudIcon :name="entry.running || retry ? 'sync' : 'play'" :size="16" />
      </button>
      <ActionMenu placement="bottom-end" :persistent="false">
        <button type="button" class="icon-button more" :aria-label="`${task.taskname} 更多操作`" title="更多操作">
          <CloudIcon name="more" :size="19" />
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item @click="expanded = true">查看详情</el-dropdown-item>
            <el-dropdown-item v-if="canRun" :disabled="entry.running" @click="emit('run')">{{ runText }}</el-dropdown-item>
            <el-dropdown-item v-if="canWrite" :disabled="opening" @click="emit('edit')">编辑</el-dropdown-item>
            <el-dropdown-item v-if="canWrite" @click="emit('toggle')">{{ task.enabled ? '暂停追剧' : '启用追剧' }}</el-dropdown-item>
            <el-dropdown-item v-if="canWrite" :disabled="syncing" @click="emit('snapshot')">{{ syncing ? '同步中…' : '同步保存快照' }}</el-dropdown-item>
            <el-dropdown-item v-if="canWrite" divided @click="emit('remove')"><span style="color: var(--el-color-danger)">删除任务</span></el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </ActionMenu>
    </div>
    <DramaTaskDetails v-if="expanded" v-bind="props" :run-text="runText" @close="expanded = false"
      @edit="emit('edit')" @refresh="emit('refresh')" @snapshot="emit('snapshot')" @run="emit('run')" @toggle="emit('toggle')" />
  </article>
</template>

<style scoped>
.drama-item {
  --dot: #61dfac; --fill: #fff1de; --inset: clamp(15px, 1.3vw, 24px);
  position: relative; width: 100%; min-width: 0; aspect-ratio: 1.47; border-radius: 16px; color: white;
  background: #1a1c22; box-shadow: 0 5px 14px #0000000e; transition: transform .21s var(--island-ease), box-shadow .2s var(--island-ease);
}
.running { --dot: #ffab65; --fill: #ff9354; }
.error { --dot: #ff756d; --fill: var(--dot); }
.waiting { --dot: #ffca70; --fill: var(--dot); }
.paused { --dot: #c9cbd2; --fill: #a1a4ae; }
.drama-info, .drama-info .scene, .drama-info::after { position: absolute; inset: 0; width: 100%; height: 100%; border-radius: inherit; }
.drama-info { text-align: left; isolation: isolate; overflow: hidden; border: 0; padding: 0; color: inherit; background: transparent; }
.drama-info .scene { z-index: -2; transition: transform .35s var(--island-ease); }
.scene :deep(span) { font-size: 38px; font-weight: 750; opacity: .22; transform: translateY(-25%); }
.drama-info::after {
  content: ''; z-index: -1; box-shadow: inset 0 0 0 1px #ffffff18;
  background: linear-gradient(180deg, #08090c52, transparent 29%, #06080b28 42%, #06080bbf 73%, #090b0efa);
}
.task-state, .card-title, .card-info, .provider, .drama-actions { display: flex; align-items: center; }
.task-state {
  position: absolute; left: calc(var(--inset) - 2px); top: 14px; gap: 6px; padding: 4px 9px; border-radius: 18px;
  font-size: 11px; line-height: 1.35; background: #121419b5; border: 1px solid #ffffff2e; backdrop-filter: blur(8px);
}
.task-state i { width: 6px; height: 6px; border-radius: 50%; background: var(--dot); }
.running .task-state { background: #542b15ba; }
.running .task-state i { box-shadow: 0 0 0 3px #ffab6536; }
.error .task-state { background: #551816b8; }
.drama-actions { position: absolute; top: 8px; right: 8px; gap: 2px; }
.drama-actions .icon-button { color: white; border-radius: 50%; filter: drop-shadow(0 1px 3px #0009); }
.drama-actions .icon-button:hover, .more[aria-expanded=true] { background: #10111390; }
.quick-run { opacity: 0; pointer-events: none; transition: opacity .15s var(--island-ease); }
.drama-item:focus-within .quick-run { opacity: 1; pointer-events: auto; }
.card-bottom { position: absolute; inset: auto var(--inset) var(--inset); text-shadow: 0 1px 5px #0007; }
.card-title { gap: 8px; }
.card-title strong, .provider span { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
.card-title strong { font: 700 clamp(23px, 1.95vw, 32px)/1.3 'Songti SC', 'STSong', 'Noto Serif CJK SC', SimSun, serif; letter-spacing: .4px; }
.card-title small { flex: none; padding: 1px 5px; border: 1px solid #ffffff70; color: #eeeded; font-size: 10px; letter-spacing: .5px; line-height: 1.35; font-weight: 650; border-radius: 4px; background: #12131666; }
.card-title .ended { color: #ffdbac; border-color: #ffbf7e91; background: #68310dcc; }
.card-info { gap: 7px; margin: 8px 0 12px; font-size: 12px; color: #e3e4e6; white-space: nowrap; }
.provider { gap: 5px; min-width: 0; }
.provider :deep(svg) { flex: none; }
.recent::before { content: '·'; margin-right: 7px; }
.episode-value { margin-left: auto; }
.episode-value b { font-size: 14px; color: #fff; }
.episode-track, .episode-track span { display: block; height: 3px; border-radius: 3px; background: #ffffff42; }
.episode-track span { background: var(--fill); transform-origin: left; transition: transform .32s var(--island-ease); }
@media (hover: hover) and (pointer: fine) {
  .drama-item:hover { transform: translateY(-2px); box-shadow: 0 10px 24px #0002; }
  .drama-item:hover .scene { transform: scale(1.035); }
  .drama-item:hover .quick-run { opacity: 1; pointer-events: auto; }
}
@media (min-width: 1560px) { .drama-item { aspect-ratio: 1.55; } }
@media (min-width: 768px) and (max-width: 966px) {
  .drama-item { --inset: 13px; min-height: 176px; aspect-ratio: 1.32; }
  .card-title strong { font-size: 22px; }
  .card-info { font-size: 11px; gap: 4px; }
  .recent::before { margin-right: 4px; }
}
@media (max-width: 767px) {
  .drama-item { --inset: 10px; min-height: 116px; aspect-ratio: 1.43; border-radius: 12px; }
  .task-state { left: 9px; top: 8px; gap: 4.5px; font-size: 10.5px; line-height: 1.2; padding: 3px 6px; }
  .task-state i { width: 5px; height: 5px; }
  .drama-actions { top: 0; right: 0; }
  .quick-run, .recent { display: none; }
  .card-title { gap: 5px; }
  .card-title strong { font-size: clamp(16px, 4.7vw, 20px); }
  .card-title small { font-size: 9px; padding: 1px 3px; line-height: 1.15; letter-spacing: .25px; border-radius: 3px; }
  .card-info { font-size: 10.5px; margin: 4px 0 8px; gap: 3px; }
  .provider { gap: 3px; }
  .episode-value b { font-size: 12px; }
  .episode-track, .episode-track span { height: 2.5px; }
}
@media (min-width: 461px) and (max-width: 767px) {
  .drama-item { --inset: 13px; min-height: 144px; }
  .card-info { font-size: 12px; margin: 6px 0 10px; }
  .episode-value b { font-size: 13px; }
}
@media (max-width: 374px) {
  .drama-item { --inset: 9px; min-height: 111px; }
  .card-title { gap: 3px; }
  .card-title strong { font-size: 16px; }
  .card-info { font-size: 10px; }
  .episode-value span { display: none; }
}
@media (prefers-reduced-motion: reduce) { .drama-item:hover, .drama-item:hover .scene { transform: none; } }
</style>
