<script setup lang="ts">
import type { TaskItem } from '@/features/drama/types'
import { tmdbThumbnail } from '@/features/media/matching'

const props = defineProps<{ task: TaskItem }>()
const images = computed(() => {
  const { poster_path: poster, backdrop_path: backdrop } = props.task
  return [tmdbThumbnail(backdrop, 'backdrop'), tmdbThumbnail(poster)].filter(Boolean)
})
const attempt = ref(0)
const loaded = ref(false)
const url = computed(() => images.value[attempt.value])
const initials = computed(() => Array.from(props.task.taskname.trim()).slice(0, 2).join(''))
const tone = computed(() => (props.task.id * 47 + 120) % 360)

watch([() => props.task.task_uid, () => props.task.backdrop_path, () => props.task.poster_path], () => {
  attempt.value = 0
  loaded.value = false
})
</script>

<template>
  <span class="task-cover" :style="{ '--tone': tone }" aria-hidden="true">
    <span v-if="!loaded">{{ initials }}</span>
    <img v-if="url" :key="`${task.task_uid}:${url}`" :src="url" alt="" loading="lazy" decoding="async" :class="{ loaded }"
         @load="loaded = true" @error="attempt++; loaded = false" />
  </span>
</template>

<style scoped>
.task-cover {
  position: relative; display: inline-grid; place-items: center; width: 62px; height: 44px;
  flex: none; overflow: hidden; border-radius: 8px; color: #fff; font-size: 13px; font-weight: 650;
  background: linear-gradient(139deg, hsl(var(--tone) 34% 56%), hsl(calc(var(--tone) + 31) 48% 28%));
}
.task-cover img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: 0; transition: opacity .18s var(--island-ease); }
.task-cover img.loaded { opacity: 1; }
@media (max-width: 767px) { .task-cover { width: 49px; height: 40px; border-radius: 7px; } }
</style>
