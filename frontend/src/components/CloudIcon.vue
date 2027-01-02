<script lang="ts">
const paths: Record<string, string> = {
  home: 'M3 10 12 3l9 7v9a2 2 0 0 1-2 2h-5v-7h-4v7H5a2 2 0 0 1-2-2Z',
  dash: 'M3 4a1 1 0 0 1 1-1h5a1 1 0 0 1 1 1v6H3zm11-1h6a1 1 0 0 1 1 1v10h-7zM3 14h7v7H4a1 1 0 0 1-1-1zm11 4h7v2a1 1 0 0 1-1 1h-6z',
  show: 'M5 5.5h14a2.5 2.5 0 0 1 2.5 2.5v9a2.5 2.5 0 0 1-2.5 2.5H5A2.5 2.5 0 0 1 2.5 17V8A2.5 2.5 0 0 1 5 5.5zM8.5 2l3.5 3.5L15.5 2M10 9.6v5.8l5-2.9z',
  switch: 'M3 8h17l-4-4m5 12H4l4 4',
  sync: 'M3.5 10a8.7 8.7 0 0 1 14.9-4.1L21 9m0-5v5h-5M20.5 14a8.7 8.7 0 0 1-14.9 4.1L3 15m0 5v-5h5',
  compass: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0zM16.2 7.8l-2.5 5.9-5.9 2.5 2.5-5.9z',
  search: 'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 0 1 15 0zM16 16l5 5',
  cloud: 'M7 18.5a5 5 0 0 1-.7-10A6.4 6.4 0 0 1 18.6 10a4.3 4.3 0 1 1-.6 8.5Z',
  plugin: 'M12 3l8.7 5L12 13 3.3 8zm-8.7 9.5 8.7 5 8.7-5M3.3 17l8.7 5 8.7-5',
  logs: 'M7 2.7h10A2 2 0 0 1 19 5v16.3l-3.5-2.2-3.5 2.2-3.5-2.2L5 21.3V5a2 2 0 0 1 2-2.3zM8.5 8h7m-7 4h5',
  settings: 'M10 2h4l.6 2.6 2.2 1.2 2.6-.7 2 3.4-1.9 2v3l1.9 2-2 3.4-2.6-.7-2.2 1.2L14 22h-4l-.6-2.6-2.2-1.2-2.6.7-2-3.4 1.9-2v-3l-1.9-2 2-3.4 2.6.7 2.2-1.2zM15.3 12a3.3 3.3 0 1 1-6.6 0 3.3 3.3 0 0 1 6.6 0z',
  circle: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0z',
  time: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0zM12 6.8V12l3.3 2.2',
  grid: 'M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z',
  list: 'M4 5.5h.1M4 12h.1M4 18.5h.1M9 5.5h12M9 12h12M9 18.5h12',
  disk: 'M3 13.5 5.4 5h13.2l2.4 8.5M5.2 13h13.6a2.2 2.2 0 0 1 2.2 2.2v2.5a2.2 2.2 0 0 1-2.2 2.2H5.2A2.2 2.2 0 0 1 3 17.7v-2.5A2.2 2.2 0 0 1 5.2 13zM16.7 16.4h.1',
  chevron: 'm9 6 6 6-6 6',
  down: 'm6 9 6 6 6-6',
  close: 'm6 6 12 12M18 6 6 18',
  plus: 'M12 4v16M4 12h16',
  play: 'M6.5 5a1.15 1.15 0 0 1 1.7-1L20 11a1.2 1.2 0 0 1 0 2L8.2 20a1.15 1.15 0 0 1-1.7-1Z',
  pause: 'M8.5 5v14m7-14v14',
  check: 'm4.5 12.5 5 5 10-11',
  filter: 'M3 7h5m4 0h9M3 17h9m4 0h5M12 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0zm4 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0z',
  alert: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0zM12 7v6m0 3.4v.1',
  sort: 'M4 6h10m-10 6h7m-7 6h4m10-14v16l-3-3m3 3 3-3',
  save: 'M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4M12 3v11m-4-4 4 4 4-4',
  film: 'M4 8h16v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8ZM4 8l-1-3.5L19 1.8 20 5 4 8Zm6-4.8 2.7 3.2m2-4 2.9 3.2M10 12l5 2.7-5 2.8z',
  bell: 'M19.5 10a7.5 7.5 0 1 0-15 0v3L3 16v1h18v-1l-1.5-3zM9.5 20a3.2 3.2 0 0 0 5 0',
  arrow: 'M5 12h14m-5-5 5 5-5 5',
  sky: 'M7 18a5 5 0 0 1-.7-10A6.4 6.4 0 0 1 18.6 10a4.3 4.3 0 1 1-.6 8.5M12 11v10m-3-3 3 3 3-3',
  bolt: 'M13.4 2 4 14h6l-.3 8L20 9h-7z',
  folder: 'M3 7V5a2 2 0 0 1 2-2h5l2.5 3H19a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7zm.5 2h17',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2',
  logout: 'M10 3H5a2 2 0 0 0-2 2v14q0 2 2 2h5M9 12h12m-5-5 5 5-5 5',
  moon: 'M21 14A9.5 9.5 0 0 1 10 3a9.5 9.5 0 1 0 11 11Z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  trend: 'M3 17 10 10l4 4 7-9m-6 0h6v6',
  calendar: 'M3 6q0-2 2-2h14q2 0 2 2v13q0 2-2 2H5q-2 0-2-2ZM7 2v4m10-4v4M3 9h18M7 13h2m4 0h2m-8 4h2',
  external: 'M13 4h7v7m0-7L10 14m-1-9H5q-2 0-2 2v12q0 2 2 2h12q2 0 2-2v-4',
  edit: 'm4 15-1 6 6-1L21 8l-5-5ZM13 6l5 5',
  stop: 'M5 5h14v14H5z',
}
</script>

<script setup lang="ts">
withDefaults(defineProps<{ name: string; size?: number }>(), { size: 19 })
</script>

<template>
  <svg :width="size" :height="size" class="cloud-icon" :class="`ic-${name}`" viewBox="0 0 24 24"
       fill="none" stroke="currentColor" :stroke-width="name === 'pause' ? 3 : name === 'check' ? 2.3 : 1.8"
       stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <template v-if="name === 'more'">
      <circle v-for="x in [5, 12, 19]" :key="x" :cx="x" cy="12" r="1.7" stroke="none" fill="currentColor" />
    </template>
    <path v-else :d="paths[name] || paths.circle" />
  </svg>
</template>
