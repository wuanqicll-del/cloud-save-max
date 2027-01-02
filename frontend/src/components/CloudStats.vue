<script setup lang="ts">
import CloudIcon from './CloudIcon.vue'

defineProps<{ items: readonly { label: string; value: string | number; unit?: string; icon?: string }[]; compact?: boolean }>()
</script>

<template>
  <section class="cloud-stats" :class="{ compact }" aria-label="概览统计">
    <dl>
      <div v-for="item in items" :key="item.label">
        <dt><CloudIcon v-if="item.icon" :name="item.icon" :size="16" />{{ item.label }}</dt>
        <dd><b :key="item.value">{{ item.value }}</b><span v-if="item.unit">{{ item.unit }}</span></dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.cloud-stats {
  display: flex; align-items: center; height: 138px; color: var(--ink); border-radius: var(--panel-radius);
  background: linear-gradient(90deg, var(--panel-bg) 42%, transparent 77%), url('@/assets/twilight.svg') right center / 65% 100% no-repeat, var(--panel-bg);
  box-shadow: inset 0 0 0 1px var(--panel-border);
}
dl { display: flex; width: clamp(440px, 51%, 700px); margin: 0; padding-left: 8px; }
dl > div { flex: 1; padding-left: clamp(20px, 2.55vw, 50px); }
dl > div + div { border-left: 1px solid var(--el-border-color); }
dt { font-size: 14px; font-weight: 500; line-height: 17px; display: flex; align-items: center; gap: 7px; opacity: .82; white-space: nowrap; }
dd { display: flex; align-items: baseline; gap: 6px; font-size: 13px; margin: 10px 0 0; }
dd b { font-size: 36px; font-weight: 700; letter-spacing: -.8px; line-height: 1.05; animation: island-in .2s var(--island-ease); }
dd span { opacity: .8; }
dt .cloud-icon { color: var(--accent); }
.cloud-stats.compact { height: auto; padding: 13px 0; background: var(--surface-soft); box-shadow: none; border-radius: 11px; }
.compact dl { width: 100%; padding: 0; }
.compact dl > div { padding: 0; text-align: center; }
.compact dt, .compact dd { justify-content: center; font-size: 12px; }
.compact dd { margin-top: 5px; }
.compact dd b { font-size: 20px; }
@media (max-width: 1080px) {
  .cloud-stats { height: 122px; }
  dl { width: 410px; }
  dd b { font-size: 31px; }
}
@media (max-width: 767px) {
  .cloud-stats { height: 67px; border-radius: 12px; }
  .cloud-stats:not(.compact) { background-image: linear-gradient(90deg, var(--panel-bg) 58%, transparent 86%), url('@/assets/twilight.svg'); }
  dl { width: min(72%, 335px); padding: 0; }
  dl > div { padding-left: clamp(9px, 3vw, 20px); }
  dt { font-size: 11.5px; line-height: 14px; }
  dt .cloud-icon { display: none; }
  dd { margin-top: 4px; gap: 3px; font-size: 11px; }
  dd b { font-size: 22px; }
}
@media (max-width: 374px) {
  dl { width: 77%; }
  dl > div { padding-left: 8px; }
  dt { font-size: 11px; }
  dd b { font-size: 20px; }
}
</style>
