<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import { sanitizeSuggestionQuery } from './dramaForm'
import type { SharerCommand } from './useSharers'
import type { SearchProps, TaskSuggestionItemExt } from './useTaskSuggestions'
import { useTaskSuggestions } from './useTaskSuggestions'
import { useBackStep } from '@/router/mobileBack'

const props = defineProps<SearchProps>()
const emit = defineEmits<{ preview: [item: TaskSuggestionItemExt] }>()
const { state, sharers } = props
const { isSharerPreferred, isSharerBlocked } = sharers
const {
  taskSuggestions, suggestionSummary, showSuggestions, hideSuggestionsLater,
  resetSuggestions, searchSuggestions, hideBlockedSuggestions,
} = useTaskSuggestions(props)

const authorMenu = reactive({
  visible: false,
  x: 0,
  y: 0,
  item: null as TaskSuggestionItemExt | null,
})

useBackStep(() => taskSuggestions.visible, () => { taskSuggestions.visible = false })
useBackStep(() => taskSuggestions.visible && authorMenu.visible, () => { authorMenu.visible = false })

function openAuthorMenu(event: MouseEvent, item: TaskSuggestionItemExt) {
  authorMenu.item = item
  authorMenu.x = Math.max(8, Math.min(event.clientX, window.innerWidth - 172))
  authorMenu.y = Math.max(8, Math.min(event.clientY, window.innerHeight - 102))
  authorMenu.visible = true
}

async function handleAuthorCommand(cmd: SharerCommand) {
  const item = authorMenu.item
  authorMenu.visible = false
  if (!item || (state.aggregate && detectDriveTypeByUrl(item.shareurl) !== 'quark')) return
  const author = (item.share_author_name || '').trim()
  if (!author) return
  if (!await sharers.update(author, cmd)) return
  if (cmd === 'prefer' || cmd === 'unprefer') item.is_preferred_sharer = cmd === 'prefer'
  if (cmd === 'block') hideBlockedSuggestions(author)
}

function selectSuggestion(item: TaskSuggestionItemExt) {
  const url = String(item.shareurl || '').trim()
  if (!url) return
  taskSuggestions.selectedItem = item
  emit('preview', item)
}

function markPreferred(name: string, preferred: boolean) {
  const matched = taskSuggestions.items.find((x) => (x.share_author_name || '').trim() === name)
  if (matched) matched.is_preferred_sharer = preferred
}

function reset(modeChanged = false) {
  resetSuggestions()
  if (modeChanged) authorMenu.visible = false
}

defineExpose({ reset, markPreferred, hideBlockedSuggestions })
</script>

<template>
  <el-form-item label="任务名称">
    <el-input v-model="state.taskname" placeholder="输入剧名，搜索网盘资源" @focus="showSuggestions" @blur="hideSuggestionsLater">
      <template #append>
        <el-button
          :disabled="sanitizeSuggestionQuery(state.taskname).length < 2"
          :loading="taskSuggestions.loading"
          @mousedown.prevent
          @click="searchSuggestions"
        >
          <CloudIcon v-if="!taskSuggestions.loading" name="search" :size="15" />搜索
        </el-button>
      </template>
    </el-input>
    <div v-if="taskSuggestions.visible" class="task-suggestions">
      <div class="task-suggestions__tip">
        <span v-if="!taskSuggestions.total && taskSuggestions.notice">{{ taskSuggestions.notice }}</span>
        <template v-else>
          <span>总计 {{ taskSuggestions.total }} 条</span>
          <span v-for="part in suggestionSummary" :key="part">{{ part }}</span>
          <span v-if="taskSuggestions.receiving">搜索中…</span>
          <span v-if="taskSuggestions.notice">{{ taskSuggestions.notice }}</span>
          <strong>
            {{ taskSuggestions.unchecked ? '已验有效' : taskSuggestions.receiving || taskSuggestions.verifying ? '当前有效' : '有效' }}
            {{ taskSuggestions.items.length - taskSuggestions.unchecked }} 条
          </strong>
        </template>
      </div>
      <div
        v-for="(item, idx) in taskSuggestions.items"
        :key="`${item.shareurl}-${idx}`"
        class="task-suggestions__item"
        :class="{
          'task-suggestions__item--selected': taskSuggestions.selectedItem === item,
          'is-blocked': item.is_blocked_sharer,
          'is-preferred': item.is_preferred_sharer && !item.is_blocked_sharer,
        }"
      >
        <span
          v-if="item.datetime"
          class="task-suggestions__time"
        >{{ item.datetime }}</span>
        <div class="task-suggestions__row">
          <span v-if="!item.verified" class="task-suggestions__unchecked">未验链</span>
          <button type="button"
            v-if="item.share_author_name"
            class="task-suggestions__author"
            :class="{ 'task-suggestions__author--active': authorMenu.visible && authorMenu.item === item }"
            @mousedown.prevent @click.stop="openAuthorMenu($event, item)"
          >{{ item.share_author_name }}</button>
          <button type="button"
            class="task-suggestions__name"
            @mousedown.prevent
            @click="selectSuggestion(item)"
          >{{ item.taskname }}</button>
        </div>
      </div>
      <teleport to="body">
        <div
          v-if="authorMenu.visible"
          class="author-menu-overlay"
          @click="authorMenu.visible = false"
        ></div>
        <div
          v-if="authorMenu.visible"
          class="author-menu"
          :style="{ left: authorMenu.x + 'px', top: authorMenu.y + 'px' }"
        >
          <button type="button" class="author-menu__item" @click="handleAuthorCommand(isSharerPreferred(authorMenu.item?.share_author_name || '') ? 'unprefer' : 'prefer')">{{ isSharerPreferred(authorMenu.item?.share_author_name || '') ? '移除优选' : '加入优质分享者' }}</button>
          <button type="button" class="author-menu__item author-menu__item--danger" @click="handleAuthorCommand(isSharerBlocked(authorMenu.item?.share_author_name || '') ? 'unblock' : 'block')">{{ isSharerBlocked(authorMenu.item?.share_author_name || '') ? '取消屏蔽' : '屏蔽此分享者' }}</button>
        </div>
      </teleport>
    </div>
  </el-form-item>
</template>

<style scoped>
.task-suggestions {
  width: 100%;
  min-width: 0;
  margin-top: 9px;
  border-radius: 11px;
  border: 1px solid var(--panel-border);
  background: var(--panel-bg);
  max-height: min(38vh, 325px);
  overflow-y: auto;
  overscroll-behavior: contain;
}
.task-suggestions__tip {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  line-height: 1.6;
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--text-secondary);
  padding: 9px 12px;
  background: var(--surface-soft);
}
.task-suggestions__tip strong { color: var(--accent); }
.task-suggestions__item { display: grid; gap: 4px; padding: 9px 12px; border-top: 1px solid var(--panel-border); font-size: 13px; line-height: 1.5; }
.task-suggestions__item.is-blocked { background: var(--el-color-danger-light-9); }
.task-suggestions__item.is-preferred { background: var(--tint); }
.task-suggestions__item--selected { background: var(--tint); box-shadow: inset 3px 0 var(--accent); }
.task-suggestions__row { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; min-width: 0; }
.task-suggestions__unchecked, .task-suggestions__time { font-size: 11px; color: var(--text-secondary); }
.task-suggestions__unchecked { color: var(--el-color-warning); }
.task-suggestions button, .author-menu button { cursor: pointer; background: none; font: inherit; text-align: left; padding: 0; border: none; color: var(--ink); overflow-wrap: anywhere; }
.task-suggestions .task-suggestions__name { font-weight: 550; flex: 1 1 150px; min-width: 0; }
.task-suggestions__name:hover { color: var(--accent); }
.task-suggestions .task-suggestions__author { color: var(--accent); font-size: 12px; background: var(--el-color-primary-light-8); padding: 3px 6px; border-radius: 6px; }
.task-suggestions .task-suggestions__author:hover, .task-suggestions .task-suggestions__author--active { background: var(--el-color-primary-light-7); }
.author-menu-overlay { position: fixed; inset: 0; z-index: 9999; }
.author-menu {
  position: fixed;
  z-index: 10000;
  background: var(--panel-bg);
  border: 1px solid var(--panel-border);
  border-radius: 12px;
  padding: 5px;
  box-shadow: 0 6px 20px rgba(12, 42, 45, .13);
  width: 164px;
}
.author-menu .author-menu__item { width: 100%; padding: 9px 12px; line-height: 20px; border-radius: 7px; font-size: 13px; }
.author-menu .author-menu__item:hover { background-color: var(--surface-soft); }
.author-menu .author-menu__item--danger { color: var(--el-color-danger); }
.author-menu .author-menu__item--danger:hover { background-color: var(--el-color-danger-light-9); }
</style>
