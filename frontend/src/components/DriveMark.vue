<script setup lang="ts">
import CloudIcon from './CloudIcon.vue'

withDefaults(defineProps<{ type?: string | null; size?: number }>(), { size: 19 })
</script>

<template>
  <svg v-if="type && ['quark', '115', 'baidu', 'aliyun'].includes(type)" :width="size" :height="size" class="drive-mark" viewBox="0 0 24 24" aria-hidden="true">
    <g v-if="type === 'quark'">
      <path fill="#2567f6" fill-rule="evenodd" d="M12 1.8a10 10 0 1 0 0 20h10l-3.1-3.6A10 10 0 0 0 12 1.8zM12 6a5.85 5.85 0 1 0 0 11.7A5.85 5.85 0 1 0 12 6z"/>
      <path d="M12 14h5l5 7.8h-5z" fill="#32c0fa"/>
    </g>
    <g v-else-if="type === '115'">
      <circle cx="12" cy="12" r="10.6" fill="#188dfb"/>
      <path d="M5.7 9v7m4.4-8v8M18 8h-4.6v4h2.5c3.6 0 2.8 4.4 0 4.4h-2.5" stroke="white" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <g v-else-if="type === 'baidu'">
      <path d="M3 10a4.4 4.4 0 0 1 7-4L17 11" stroke="#f44c58" fill="none" stroke-width="4.1" stroke-linecap="round"/>
      <path d="M21 14a4.2 4.2 0 0 1-7 4l-7-5" fill="none" stroke="#2386fa" stroke-width="4.1" stroke-linecap="round"/>
      <path d="M7 13a3.6 3.6 0 1 1-3 6" fill="none" stroke="#2386fa" stroke-width="4.1" stroke-linecap="round"/>
      <path d="M17 11a3.6 3.6 0 1 1 3-6" fill="none" stroke="#f44c58" stroke-width="4.1" stroke-linecap="round"/>
    </g>
    <g v-else-if="type === 'aliyun'">
      <path d="M12.2 2C7 2 3.4 6 3.4 10.6c-4.3 4-1.2 10 4.5 10h9.2c5.5 0 8.3-7 3.2-10.4C20 5 16.8 2 12.2 2Z" fill="#7761fc"/>
      <path d="M7 14.5 12 9l5 5.5" stroke="white" stroke-width="2.4" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
    </g>
  </svg>
  <CloudIcon v-else name="cloud" class="drive-mark" :size="size" />
</template>

<style scoped>
.drive-mark { flex: none; vertical-align: middle; color: var(--accent); }
</style>
