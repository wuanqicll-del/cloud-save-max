<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import ActionMenu from '@/components/ActionMenu.vue'
import DriveMark from '@/components/DriveMark.vue'
import { driveLabel } from '@/features/drives/labels'
import type { useDramaCollection } from './useDramaCollection'
import { useBackStep } from '@/router/mobileBack'

type Collection = ReturnType<typeof useDramaCollection>
const props = defineProps<{
  filters: Collection['filters']
  tabs: Collection['tabs']['value']
  drives: string[]
}>()
const emit = defineEmits<{ reset: [] }>()
const search = ref<HTMLInputElement>()
const searchOpen = ref(false)
const filterOpen = ref(false)
useBackStep(() => searchOpen.value, clearSearch)
const statusFilter = computed(() => props.filters.category === 'paused' ? 'disabled' : props.filters.status)
const hasFilters = computed(() => statusFilter.value !== 'all' || !!props.filters.drive || props.filters.order !== 'recent')
const orders = [
  ['recent', '最近执行'], ['oldest', '最早执行'], ['gap', '缺集优先'], ['title', '剧集名称'], ['created', '最新创建'],
] as const

function close() {
  filterOpen.value = false
}

async function focusSearch() {
  searchOpen.value = true
  await nextTick()
  search.value?.focus()
}

function clearSearch() {
  props.filters.keyword = ''
  searchOpen.value = false
  search.value?.blur()
}

function shortcut(event: KeyboardEvent) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return
  if ((event.target as HTMLElement)?.closest?.('input, textarea, [contenteditable], [role="dialog"]')) return
  if (document.body.querySelector('.el-overlay:not([style*="display: none"])')) return
  event.preventDefault()
  void focusSearch()
}

function toggleSearch() {
  if (searchOpen.value) clearSearch()
  else void focusSearch()
}

onMounted(() => window.addEventListener('keydown', shortcut))
onBeforeUnmount(() => window.removeEventListener('keydown', shortcut))
defineExpose({ searchOpen, toggleSearch })
</script>

<template>
  <div v-if="searchOpen" class="search-box">
    <CloudIcon name="search" :size="17" />
    <input ref="search" v-model="filters.keyword" type="search" placeholder="搜索剧集" aria-label="搜索剧名、链接、路径或账号" @keydown.esc="clearSearch" />
    <button type="button" class="icon-button" aria-label="关闭搜索" @click="clearSearch"><CloudIcon name="close" :size="17" /></button>
  </div>
  <div class="drama-bar">
    <div class="drama-tabs" role="group" aria-label="按追剧状态筛选">
      <button v-for="tab in tabs" :key="tab.key" type="button" :aria-pressed="filters.category === tab.key"
        :class="{ active: filters.category === tab.key, paused: tab.key === 'paused', errors: tab.key === 'error' && tab.count > 0 }"
        @click="filters.category = tab.key; filters.status = 'all'">
        {{ tab.label }}<small>{{ tab.count }}</small>
      </button>
    </div>
    <div class="order-menu">
      <ActionMenu placement="bottom-end">
        <button class="order-trigger" type="button" aria-label="任务排序">
          <CloudIcon name="sort" :size="17" />{{ orders.find(([key]) => key === filters.order)?.[1] }}<CloudIcon name="down" :size="14" />
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item v-for="[key, label] in orders" :key="key" @click="filters.order = key">
              {{ label }}<CloudIcon v-if="key === filters.order" name="check" :size="16" />
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </ActionMenu>
    </div>
    <button type="button" class="icon-button filter-trigger" :class="{ filtered: hasFilters }" title="筛选、排序与任务操作"
      aria-label="筛选、排序与任务操作" @click="filterOpen = true">
      <CloudIcon name="filter" :size="18" />
    </button>
  </div>

  <el-dialog v-model="filterOpen" title="筛选与排序" width="min(92vw, 480px)" append-to-body>
    <div class="filter-panel">
      <slot name="summary" />
      <strong>目标网盘</strong>
      <div class="choices">
        <button type="button" :aria-pressed="!filters.drive" @click="filters.drive = ''">全部网盘</button>
        <button v-for="drive in drives" :key="drive" type="button" :aria-pressed="filters.drive === drive" @click="filters.drive = drive">
          <DriveMark :type="drive" :size="16" />{{ driveLabel(drive) }}
        </button>
      </div>
      <strong>启用状态</strong>
      <div class="choices">
        <button v-for="(label, status) in { all: '全部', enabled: '已启用', disabled: '已暂停' }" :key="status" type="button"
          :aria-pressed="statusFilter === status" @click="filters.status = status; filters.category = 'all'">{{ label }}</button>
      </div>
      <strong>任务顺序</strong>
      <div class="choices">
        <button v-for="[order, label] in orders" :key="order" type="button" :aria-pressed="filters.order === order"
          @click="filters.order = order">{{ label }}</button>
      </div>
      <strong>任务操作</strong>
      <div class="choices"><slot name="actions" :close="close" /></div>
    </div>
    <template #footer>
      <el-button @click="emit('reset'); clearSearch()">重置筛选</el-button>
      <el-button type="primary" @click="close">完成</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.drama-bar, .drama-tabs, .drama-tabs button, .search-box, .order-trigger, .choices, .choices button {
  display: flex; align-items: center;
}
.drama-bar { min-height: 40px; gap: 12px; margin-bottom: 22px; color: var(--text-secondary); }
.drama-tabs { margin-right: auto; gap: 8px; min-width: 0; overflow-x: auto; scrollbar-width: none; }
.drama-tabs::-webkit-scrollbar { display: none; }
.drama-tabs button, .order-trigger, .choices button {
  color: inherit; background: transparent; border: 0; font: inherit; padding: 0; flex: none;
}
.drama-tabs button { height: 35px; padding: 0 16px; gap: 8px; font-size: 13px; white-space: nowrap; font-weight: 500; border-radius: 20px; background: var(--surface-soft); color: var(--regular); }
.drama-tabs button:focus-visible { outline-offset: -2px; }
.drama-tabs small { font-size: 12px; color: var(--text-secondary); }
.drama-tabs button:not(.active):hover { background: var(--panel-border); }
.drama-tabs .errors small { color: var(--el-color-danger); }
.drama-tabs button.active { background: var(--ink); color: var(--canvas); font-weight: 650; }
.drama-tabs .active small { color: inherit; opacity: .82; font-weight: 550; }
.order-menu { display: flex; border-right: 1px solid var(--panel-border); padding-right: 16px; }
.order-trigger { gap: 8px; font-size: 13px; color: var(--regular); }
.order-trigger:hover { color: var(--accent); }
.search-box { padding-left: 12px; gap: 7px; color: var(--muted); background: var(--panel-bg); min-height: 40px; border-radius: 11px; border: 1px solid var(--panel-border); margin-bottom: 12px; animation: island-in .16s var(--island-ease); }
.search-box:focus-within { border-color: var(--accent); }
.search-box input { background: transparent; min-width: 0; width: 100%; font: inherit; font-size: 13px; border: 0; outline: none; padding: 0; color: var(--ink); }
.search-box input::placeholder { color: var(--muted); }
.filter-trigger.filtered { color: var(--accent); background: var(--tint); }
.filter-panel { display: grid; gap: 10px; }
.filter-panel strong:not(:first-child) { margin-top: 8px; }
.choices { gap: 8px; flex-wrap: wrap; }
.choices button { color: var(--text-secondary); border: 1px solid var(--panel-border); border-radius: 9px; padding: 7px 12px; gap: 7px; font-size: 13px; }
.choices button:hover, .choices button[aria-pressed=true] { color: var(--accent); background: var(--tint); border-color: var(--accent); }
.choices :slotted(.el-button) { margin: 0; }
@media (max-width: 966px) { .drama-tabs button { padding-inline: 12px; } }
@media (max-width: 767px) {
  .drama-bar { min-height: 44px; margin-bottom: 8px; gap: 6px; }
  .drama-tabs { gap: 6px; }
  .drama-tabs button { height: 30px; font-size: 12px; gap: 5px; padding-inline: 11px; }
  .drama-tabs small { font-size: 11px; }
  .order-menu { display: none; }
  .search-box { margin-bottom: 3px; }
  .search-box input { font-size: 16px; }
}
@media (max-width: 460px) {
  .drama-tabs .paused { display: none; }
}
@media (max-width: 374px) {
  .drama-tabs { gap: 4px; }
  .drama-tabs button { font-size: 11.5px; padding-inline: 8px; gap: 4px; }
  .drama-tabs small { font-size: 10px; }
}
</style>
