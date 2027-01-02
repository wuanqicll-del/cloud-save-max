<script setup lang="ts">
import { useTMDBSettings } from './useTMDBSettings'

const props = defineProps<{ canWrite: boolean }>()

const { tmdbLoading, tmdbSaving, tmdb, refreshTMDB, saveTMDB } = useTMDBSettings({
  canWrite: () => props.canWrite,
})

defineExpose({ load: refreshTMDB })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <div>TMDB 配置</div>
      <div class="manage-actions">
        <el-button text :loading="tmdbLoading" @click="refreshTMDB">刷新</el-button>
        <el-button type="primary" :loading="tmdbSaving" :disabled="!canWrite" @click="saveTMDB">保存</el-button>
      </div>
    </header>

    <el-form class="manage-form" label-position="top" :disabled="tmdbLoading">
      <el-form-item class="is-wide" label="API Key（留空不修改）">
        <el-input v-model="tmdb.apiKeyInput" type="password" show-password :placeholder="tmdb.hasApiKey ? '已配置（留空不修改）' : '请输入 TMDB API Key'" />
      </el-form-item>
      <el-form-item label="语言">
        <el-select v-model="tmdb.language">
          <el-option label="中文（zh-CN）" value="zh-CN" />
          <el-option label="英文（en-US）" value="en-US" />
        </el-select>
      </el-form-item>
      <el-form-item label="海报语言">
        <el-select v-model="tmdb.posterLanguage">
          <el-option label="中文（zh-CN）" value="zh-CN" />
          <el-option label="原始语言（original）" value="original" />
        </el-select>
      </el-form-item>
    </el-form>
  </section>
</template>
