<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { fetchTMDBCacheItem, fetchTMDBCacheStatus } from '@/features/cache/tmdb/api'
import type { TMDBCacheItem, TMDBCacheListItem, TMDBCacheStatus } from '@/features/cache/tmdb/types'
import { fmtTime } from './cacheTime'

defineProps<{ canWrite: boolean; isMobile: boolean }>()
const emit = defineEmits<{
  refresh: [row: TMDBCacheListItem]
  ttl: [row: TMDBCacheListItem]
  remove: [row: TMDBCacheListItem]
}>()

const PAYLOAD_PREVIEW_LIMIT = 50_000
const PAYLOAD_PRETTY_LIMIT = 200_000

const drawer = reactive({
  visible: false,
  loading: false,
  row: null as TMDBCacheListItem | null,
  status: null as TMDBCacheStatus | null,
  tab: 'status' as 'status' | 'payload',
  payloadLoading: false,
  payloadItem: null as TMDBCacheItem | null,
})

async function openDrawer(row: TMDBCacheListItem) {
  drawer.visible = true
  drawer.row = row
  drawer.status = null
  drawer.tab = 'status'
  drawer.payloadLoading = false
  drawer.payloadItem = null
  drawer.loading = true
  try {
    drawer.status = await fetchTMDBCacheStatus({ media_type: row.media_type, tmdb_id: row.tmdb_id })
  } finally {
    drawer.loading = false
  }
}

function isCurrent(mediaType: string, tmdbId: number) {
  return drawer.visible && drawer.row?.tmdb_id === tmdbId && drawer.row.media_type === mediaType
}

async function refreshIfCurrent(mediaType: string, tmdbId: number) {
  if (isCurrent(mediaType, tmdbId)) {
    drawer.status = await fetchTMDBCacheStatus({ media_type: mediaType, tmdb_id: tmdbId })
  }
}

function closeIfCurrent(row: TMDBCacheListItem) {
  if (isCurrent(row.media_type, row.tmdb_id)) drawer.visible = false
}

async function loadDrawerPayload() {
  const row = drawer.row
  if (!row) return
  if (drawer.payloadLoading) return
  if (drawer.payloadItem) return
  drawer.payloadLoading = true
  try {
    drawer.payloadItem = await fetchTMDBCacheItem({ media_type: row.media_type, tmdb_id: row.tmdb_id })
  } finally {
    drawer.payloadLoading = false
  }
}

const drawerPayloadRaw = computed(() => String(drawer.payloadItem?.payload_json || ''))
const drawerPayloadSize = computed(() => drawerPayloadRaw.value.length)
const drawerPayloadTooLarge = computed(() => drawerPayloadSize.value > PAYLOAD_PRETTY_LIMIT)
const drawerPayloadPreview = computed(() => {
  const raw = drawerPayloadRaw.value
  if (!raw) return ''
  if (raw.length <= PAYLOAD_PREVIEW_LIMIT) return raw
  return `${raw.slice(0, PAYLOAD_PREVIEW_LIMIT)}\n...（已截断，仅展示前 ${PAYLOAD_PREVIEW_LIMIT} 字符；建议使用“下载”查看全文）`
})

const drawerPayloadText = computed(() => {
  const raw = drawerPayloadRaw.value.trim()
  if (!raw) return ''
  if (drawerPayloadTooLarge.value) return drawerPayloadPreview.value
  try {
    const obj = JSON.parse(raw)
    return JSON.stringify(obj, null, 2)
  } catch {
    return raw
  }
})

async function copyDrawerPayloadRaw() {
  const text = String(drawerPayloadRaw.value || '')
  if (!text) return
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
    } else {
      const textarea = document.createElement('textarea')
      textarea.value = text
      textarea.style.position = 'fixed'
      textarea.style.top = '0'
      textarea.style.left = '0'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      textarea.setSelectionRange(0, 99999)
      document.execCommand('copy')
      document.body.removeChild(textarea)
    }
    ElMessage.success('缓存数据已复制')
  } catch {
    ElMessage.error('复制失败')
  }
}

function downloadDrawerPayload() {
  const raw = String(drawerPayloadRaw.value || '')
  if (!raw) return
  const name = drawer.row ? `${drawer.row.media_type}-${drawer.row.tmdb_id}.json` : 'tmdb-cache.json'
  const blob = new Blob([raw], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

watch(
  () => drawer.tab,
  (tab) => {
    if (tab === 'payload') loadDrawerPayload()
  },
)

defineExpose({ openDrawer, refreshIfCurrent, closeIfCurrent })
</script>

<template>
  <el-drawer v-model="drawer.visible" title="缓存详情" :size="isMobile ? '100%' : '720px'">
    <div v-if="!drawer.row" class="mini">未选择条目</div>
    <div v-else>
      <div class="detail__title">
        <div class="detail__name">{{ drawer.row.display_title || '-' }}</div>
        <div class="detail__meta">{{ drawer.row.media_type }}:{{ drawer.row.tmdb_id }}</div>
      </div>
      <div class="manage-actions detail__actions">
        <el-button size="small" :disabled="!canWrite" @click="emit('refresh', drawer.row)">强制刷新</el-button>
        <el-button size="small" :disabled="!canWrite" @click="emit('ttl', drawer.row)">设置 TTL</el-button>
        <el-button size="small" type="danger" :disabled="!canWrite" @click="emit('remove', drawer.row)">删除</el-button>
      </div>

      <el-divider />

      <el-tabs v-model="drawer.tab">
        <el-tab-pane label="状态" name="status">
          <div v-if="drawer.loading" class="mini">加载中...</div>
          <div v-else-if="drawer.status" class="kv">
            <div class="kv__row"><div class="kv__k">TMDB 已配置</div><div class="kv__v">{{ drawer.status.configured ? '是' : '否' }}</div></div>
            <div class="kv__row"><div class="kv__k">已有缓存</div><div class="kv__v">{{ drawer.status.exists ? '是' : '否' }}</div></div>
            <div class="kv__row"><div class="kv__k">获取时间</div><div class="kv__v">{{ fmtTime(drawer.status.fetched_at || null) }}</div></div>
            <div class="kv__row"><div class="kv__k">过期时间</div><div class="kv__v">{{ fmtTime(drawer.status.expires_at || null) }}</div></div>
            <div class="kv__row"><div class="kv__k">最近访问</div><div class="kv__v">{{ fmtTime(drawer.status.last_accessed_at || null) }}</div></div>
            <div class="kv__row"><div class="kv__k">正在刷新</div><div class="kv__v">{{ drawer.status.refresh_in_progress ? '是' : '否' }}</div></div>
            <div class="kv__row"><div class="kv__k">失败次数</div><div class="kv__v">{{ drawer.status.fail_count || 0 }}</div></div>
            <div v-if="drawer.status.last_error" class="kv__row">
              <div class="kv__k">最近错误</div>
              <div class="kv__v kv__v--error">{{ drawer.status.last_error }}</div>
            </div>
          </div>
        </el-tab-pane>
        <el-tab-pane label="缓存数据" name="payload">
          <div class="payload__actions">
            <el-button size="small" :loading="drawer.payloadLoading" @click="loadDrawerPayload">加载</el-button>
            <el-button size="small" :disabled="!drawerPayloadRaw" @click="copyDrawerPayloadRaw">复制原始</el-button>
            <el-button size="small" :disabled="!drawerPayloadRaw" @click="downloadDrawerPayload">下载</el-button>
            <el-tag v-if="drawer.payloadItem?.update_weekdays?.length" type="info">
              更新星期：{{ drawer.payloadItem?.update_weekdays?.join(',') }}
            </el-tag>
          </div>
          <el-alert
            v-if="drawerPayloadTooLarge"
            class="payload__alert"
            title="缓存数据过大：仅展示截断预览以避免页面卡死"
            type="warning"
            show-icon
            :closable="false"
          />
          <div v-if="drawer.payloadLoading" class="mini">加载中...</div>
          <div v-else-if="drawer.status && !drawer.status.exists" class="mini">未找到缓存条目（可能尚未写入缓存）</div>
          <div v-else-if="drawerPayloadText" class="payload__box">
            <div class="payload__meta">大小：{{ drawerPayloadSize }} 字符</div>
            <pre class="payload__pre">{{ drawerPayloadText }}</pre>
          </div>
          <div v-else class="mini">无缓存数据</div>
        </el-tab-pane>
      </el-tabs>
    </div>
  </el-drawer>
</template>

<style scoped>
.mini {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.detail__title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}
.detail__name {
  font-size: 16px;
  overflow-wrap: anywhere;
  font-weight: 600;
}
.detail__meta {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.detail__actions {
  margin-top: 10px;
}
.kv {
  display: grid;
  gap: 8px;
}
.kv__row {
  display: grid;
  grid-template-columns: 128px minmax(0, 1fr);
  padding-bottom: 8px;
  border-bottom: 1px solid var(--panel-border);
  gap: 10px;
}
.kv__k {
  color: var(--el-text-color-secondary);
}
.kv__v--error {
  color: var(--el-color-danger);
  word-break: break-word;
}
.payload__actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.payload__alert {
  margin-bottom: 10px;
}
.payload__box {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 16px;
  background: var(--el-fill-color-blank);
  overflow: hidden;
}
.payload__meta {
  padding: 10px 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.payload__pre {
  margin: 0;
  padding: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 12px;
  line-height: 1.5;
  max-height: 65vh;
  overflow: auto;
}

@media (max-width: 767px) {
  .kv__row {
    grid-template-columns: 96px minmax(0, 1fr);
  }
}
</style>
