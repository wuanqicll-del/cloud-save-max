<script setup lang="ts">
import { ElMessage } from 'element-plus'

import type { SharerFilterConfig } from './filters'

const props = defineProps<{ canWrite: boolean }>()

const sharerFilter = reactive({
  loading: false,
  saving: false,
  preferred: [] as string[],
  blocked: [] as string[],
  validate_batch_size: 5,
  preview_cache_ttl_seconds: 300,
  transfer_preview_cache_minutes: 10,
})

const sharerDialog = reactive({
  visible: false,
  type: 'preferred' as 'preferred' | 'blocked',
  inputValue: '',
})

function removeSharer(name: string) {
  const type = sharerDialog.type
  sharerFilter[type] = sharerFilter[type].filter((x) => x !== name)
}

function addSharerFromInput() {
  const raw = (sharerDialog.inputValue || '').trim()
  if (!raw) return
  const list = sharerFilter[sharerDialog.type]
  for (const name of raw.split('|').map((s) => s.trim()).filter(Boolean)) {
    if (!list.includes(name)) list.push(name)
  }
  sharerDialog.inputValue = ''
}

function applySharerFilter(data: SharerFilterConfig) {
  sharerFilter.preferred = (data.preferred_sharers || '').split('|').map((s: string) => s.trim()).filter(Boolean)
  sharerFilter.blocked = (data.blocked_sharers || '').split('|').map((s: string) => s.trim()).filter(Boolean)
  sharerFilter.validate_batch_size = data.validate_batch_size || 5
  sharerFilter.preview_cache_ttl_seconds = data.preview_cache_ttl_seconds || 300
  sharerFilter.transfer_preview_cache_minutes = data.transfer_preview_cache_minutes ?? 10
}

async function loadSharerFilter() {
  sharerFilter.loading = true
  try {
    const { fetchSharerFilterSettings } = await import('./filters')
    const data = await fetchSharerFilterSettings()
    applySharerFilter(data)
  } finally {
    sharerFilter.loading = false
  }
}

async function saveSharerFilter() {
  if (!props.canWrite) return
  sharerFilter.saving = true
  try {
    const { updateSharerFilterSettings } = await import('./filters')
    const payload = {
      preferred_sharers: sharerFilter.preferred.join('|'),
      blocked_sharers: sharerFilter.blocked.join('|'),
      validate_batch_size: Number(sharerFilter.validate_batch_size) || 5,
      preview_cache_ttl_seconds: Number(sharerFilter.preview_cache_ttl_seconds) || 300,
      transfer_preview_cache_minutes: sharerFilter.transfer_preview_cache_minutes ?? 10,
    }
    const data = await updateSharerFilterSettings(payload)
    applySharerFilter(data)
    ElMessage.success('已保存')
  } finally {
    sharerFilter.saving = false
  }
}

defineExpose({ load: loadSharerFilter })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <span>分享者过滤</span>
      <div class="manage-actions">
        <el-button text :loading="sharerFilter.loading" @click="loadSharerFilter">刷新</el-button>
        <el-button type="primary" :loading="sharerFilter.saving" :disabled="!canWrite" @click="saveSharerFilter">保存</el-button>
      </div>
    </header>
    <el-form class="manage-form" label-position="top">
      <el-form-item label="优选分享者">
        <el-button @click="sharerDialog.type = 'preferred'; sharerDialog.visible = true">
          管理名单（{{ sharerFilter.preferred.length }} 人）
        </el-button>
      </el-form-item>
      <el-form-item label="屏蔽分享者">
        <el-button @click="sharerDialog.type = 'blocked'; sharerDialog.visible = true">
          管理名单（{{ sharerFilter.blocked.length }} 人）
        </el-button>
      </el-form-item>
    </el-form>
    <el-dialog
      v-model="sharerDialog.visible"
      :title="sharerDialog.type === 'preferred' ? '优选分享者名单' : '屏蔽分享者名单'"
      width="420px"
      append-to-body
    >
      <div class="sharer-tag-list">
        <div class="sharer-tag-input">
          <el-input v-model="sharerDialog.inputValue" placeholder="名称，多个用 | 分隔" @keyup.enter="addSharerFromInput" />
          <el-button type="primary" :disabled="!sharerDialog.inputValue?.trim()" @click="addSharerFromInput">添加</el-button>
        </div>
        <el-tag
          v-for="name in sharerFilter[sharerDialog.type]"
          :key="name"
          :type="sharerDialog.type === 'preferred' ? 'success' : 'danger'"
          closable
          :disabled="!canWrite"
          @close="removeSharer(name)"
        >{{ name }}</el-tag>
        <span v-if="!sharerFilter[sharerDialog.type].length" class="sharer-tag-empty">
          暂无，可手动输入添加或在搜索结果中点击分享者名称添加
        </span>
      </div>
    </el-dialog>
  </section>

  <section class="manage-section">
    <header class="manage-title">
      <span>验证与缓存</span>
      <el-button type="primary" :loading="sharerFilter.saving" :disabled="!canWrite" @click="saveSharerFilter">保存</el-button>
    </header>
    <el-form class="manage-form" label-position="top">
      <el-form-item label="验证并行数">
        <el-input-number v-model="sharerFilter.validate_batch_size" :min="1" :max="20" :disabled="!canWrite" />
        <div class="form-item-hint">默认 5 条。并行数越大，网盘账号负担越重。</div>
      </el-form-item>
      <el-form-item label="搜索验证缓存时长（秒）">
        <el-input-number v-model="sharerFilter.preview_cache_ttl_seconds" :min="30" :max="3600" :disabled="!canWrite" />
        <div class="form-item-hint">文件列表默认缓存 300 秒。时间越短，请求越多。</div>
      </el-form-item>
      <el-form-item label="转存预览缓存时长（分钟）">
        <el-input-number v-model="sharerFilter.transfer_preview_cache_minutes" :min="0" :precision="0" :disabled="!canWrite" />
        <div class="form-item-hint">默认 10 分钟，设为 0 关闭。缓存期间再次打开同一目录会显示上次的预览。</div>
      </el-form-item>
    </el-form>
  </section>
</template>

<style scoped>
.sharer-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.sharer-tag-empty {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}
.sharer-tag-input {
  display: flex;
  gap: 8px;
  width: 100%;
  margin-bottom: 8px;
}
</style>
