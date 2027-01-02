<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import type { TMDBBrief } from './types'
import { tmdbThumbnail } from './matching'

defineProps<{
  items: TMDBBrief[]
  selectedId: number
  mediaType: string
}>()
const emit = defineEmits<{ select: [id: number] }>()
</script>

<template>
  <div class="matches" role="group" aria-label="TMDB 候选条目">
    <button
      v-for="item in items" :key="item.id ?? item.title ?? item.name ?? ''" type="button" class="match"
      :aria-pressed="Boolean(selectedId) && selectedId === Number(item.id)" @click="emit('select', Number(item.id) || 0)"
    >
      <span class="match__poster">
        <CloudIcon name="film" :size="19" />
        <el-image v-if="item.poster_path" :src="tmdbThumbnail(item.poster_path)" fit="cover" alt="">
          <template #error><span /></template>
        </el-image>
      </span>
      <span class="match__copy">
        <strong>{{ mediaType === 'movie' ? item.title : item.name }}</strong>
        <span class="match__meta">
          <span>{{ mediaType === 'movie' ? item.release_date : item.first_air_date }}</span>
          <span v-if="item.vote_average != null" class="match__rating">★ {{ Number(item.vote_average).toFixed(1) }}</span>
        </span>
        <slot :row="item">
          <span v-if="item.overview" class="match__overview" :title="item.overview">{{ item.overview }}</span>
        </slot>
      </span>
      <span class="match__selection">
        <CloudIcon v-if="selectedId && selectedId === Number(item.id)" name="check" :size="14" />
      </span>
    </button>
  </div>
</template>

<style scoped>
.matches { display: grid; gap: 6px; max-height: min(52vh, 550px); overflow-y: auto; overscroll-behavior: contain; }
.match {
  display: grid;
  grid-template-columns: 54px minmax(0, 1fr) 19px;
  align-items: center;
  gap: 14px;
  width: 100%;
  min-width: 0;
  text-align: left;
  border: 1px solid var(--panel-border);
  background: var(--panel-bg);
  border-radius: 12px;
  color: var(--text-secondary);
  padding: 10px 14px 10px 10px;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  line-height: 1.55;
  outline-offset: -3px;
}
.match:hover { border-color: var(--accent); }
.match[aria-pressed=true] { border-color: var(--accent); background: var(--tint); }
.match__poster, .match__selection { display: grid; place-items: center; }
.match__poster { position: relative; aspect-ratio: 2/3; background: var(--surface-soft); color: var(--muted); border-radius: 7px; overflow: hidden; }
.match__poster :deep(.el-image) { position: absolute; inset: 0; width: 100%; height: 100%; }
.match__selection { border-radius: 50%; border: 1px solid var(--el-border-color); width: 19px; height: 19px; }
.match[aria-pressed=true] .match__selection { border-color: var(--accent); background: var(--accent); color: var(--panel-bg); }
.match__copy { display: grid; gap: 3px; overflow-wrap: anywhere; }
.match__copy strong { font-size: 15px; font-weight: 650; color: var(--ink); }
.match__meta { display: flex; flex-wrap: wrap; gap: 8px; font-variant-numeric: tabular-nums; }
.match__overview { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.match__rating { color: var(--el-color-warning); font-weight: 650; }
@media (max-width: 767px) {
  .match { gap: 9px; grid-template-columns: 42px minmax(0, 1fr) 19px; padding: 8px; }
  .match__copy strong { font-size: 14px; }
  .match__overview { display: none; }
}
</style>
