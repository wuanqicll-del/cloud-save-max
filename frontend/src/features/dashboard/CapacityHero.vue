<script setup lang="ts">
import type { CapacitySummary } from './api'
import { formatBytes, formatPercent } from '@/features/drives/capacity'

defineProps<{ summary: CapacitySummary }>()
</script>

<template>
  <div v-if="summary.capacity_account_count" class="capacity-hero">
    <span><b>{{ formatBytes(summary.total_used_space ?? (summary.usage_ratio === 0 ? 0 : null)) }}</b> / {{ formatBytes(summary.total_space) }}</span>
    <strong>{{ formatPercent(summary.usage_ratio) }}</strong>
    <el-progress v-if="summary.usage_ratio != null" :percentage="Math.min(100, Math.max(0, summary.usage_ratio * 100))" :show-text="false" :stroke-width="7" />
  </div>
</template>

<style scoped>
.capacity-hero { display: grid; grid-template-columns: 1fr auto; gap: 10px; color: var(--text-secondary); margin-top: 15px; align-items: baseline; }
.capacity-hero b { color: var(--ink); font-size: 19px; }
.capacity-hero strong { color: var(--accent); }
.el-progress { grid-column: 1 / -1; }
</style>
