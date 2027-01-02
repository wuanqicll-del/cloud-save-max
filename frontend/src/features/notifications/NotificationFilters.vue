<script setup lang="ts">
import type { NotificationConfig } from '@/features/notifications/api'
import { splitKeywords } from './notificationConfig'

defineProps<{ canWrite: boolean; saving: boolean }>()
const emit = defineEmits<{ save: [] }>()
const configData = defineModel<NotificationConfig['config']>({ required: true })

function onExcludeKeywordsChange(val: string) {
  configData.value.__exclude_keywords = splitKeywords(val)
}

function onFilterKeywordsChange(val: string) {
  configData.value.__filter_keywords = splitKeywords(val)
}

function toggleExcludeMode() {
  configData.value.__exclude_mode = configData.value.__exclude_mode === 'all' ? 'any' : 'all'
}

function toggleFilterMode() {
  configData.value.__filter_mode = configData.value.__filter_mode === 'any' ? 'all' : 'any'
}
</script>

<template>
  <section class="glass-panel manage-panel">
    <div class="manage-section">
      <header class="manage-title">
        <span>通知过滤</span>
        <el-button type="primary" size="small" :loading="saving" :disabled="!canWrite" @click="emit('save')">保存</el-button>
      </header>
      <el-form label-position="top" class="manage-form">
        <el-form-item label="关键词排除">
          <el-input
            v-model="configData.__exclude_keywords_text"
            placeholder="链接失效|已被取消"
            :disabled="!canWrite"
            @input="onExcludeKeywordsChange"
          >
            <template #append>
              <el-button
                @click="toggleExcludeMode"
              >{{ (configData.__exclude_mode === 'all') ? '包含所有' : '包含任意' }}</el-button>
            </template>
          </el-input>
          <div class="manage-note">通知内容{{ configData.__exclude_mode === 'all' ? '同时包含所有关键词' : '包含任意一个关键词' }}时不发送</div>
        </el-form-item>
        <el-form-item label="关键词包含">
          <el-input
            v-model="configData.__filter_keywords_text"
            placeholder="转存成功|新增"
            :disabled="!canWrite"
            @input="onFilterKeywordsChange"
          >
            <template #append>
              <el-button
                @click="toggleFilterMode"
              >{{ (configData.__filter_mode === 'any') ? '包含任意' : '包含所有' }}</el-button>
            </template>
          </el-input>
          <div class="manage-note">只有通知内容{{ configData.__filter_mode === 'any' ? '包含任意一个关键词' : '同时包含所有关键词' }}时才发送，留空则不过滤</div>
        </el-form-item>
      </el-form>
    </div>
  </section>
</template>

<style scoped>
.manage-form {
  max-width: none;
}
</style>
