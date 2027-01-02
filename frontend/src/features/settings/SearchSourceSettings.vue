<script setup lang="ts">
import { useSearchSources } from '@/features/search/useSearchSources'

const props = defineProps<{ canWrite: boolean }>()

const { sourcesLoading, sourceSavingKey, selectedSource, sources, refreshSources, saveSource } = useSearchSources({
  mode: 'settings',
  canWrite: () => props.canWrite,
})

defineExpose({ load: refreshSources })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <div>搜索源</div>
      <div class="manage-actions">
        <el-button text :loading="sourcesLoading" @click="refreshSources">刷新</el-button>
        <el-button type="primary" :loading="!!sourceSavingKey" :disabled="!canWrite" @click="saveSource(selectedSource)">保存</el-button>
      </div>
    </header>
    <el-form class="manage-form" label-position="top" :disabled="sourcesLoading">
      <el-form-item label="搜索引擎">
        <el-select v-model="selectedSource" style="width: 100%">
          <el-option label="PanSou" value="pansou" />
          <el-option label="CloudSaver" value="cloudsaver" />
        </el-select>
      </el-form-item>
      <el-form-item label="启用">
        <el-switch v-if="selectedSource === 'pansou'" v-model="sources.pansou.enabled" :disabled="!canWrite" />
        <el-switch v-else v-model="sources.cloudsaver.enabled" :disabled="!canWrite" />
      </el-form-item>

      <template v-if="selectedSource === 'pansou'">
        <el-form-item label="服务器">
          <el-input v-model="sources.pansou.server" placeholder="例如：https://so.252035.xyz" />
        </el-form-item>
        <el-form-item label="补查等待时间（秒）">
          <el-input-number v-model="sources.pansou.recheckDelaySeconds" :min="0" :max="30" :precision="0" :disabled="!canWrite" />
          <div class="form-item-hint">手动搜索先显示首轮结果，自动换链合并后筛选。默认 8 秒，设为 0 不补查。</div>
        </el-form-item>
      </template>

      <template v-else>
        <el-form-item label="服务器">
          <el-input v-model="sources.cloudsaver.server" placeholder="例如：http://172.17.0.1:8008" />
        </el-form-item>
        <el-form-item label="用户名">
          <el-input v-model="sources.cloudsaver.username" placeholder="用户名" />
        </el-form-item>
        <el-form-item label="密码（留空表示不修改）">
          <el-input v-model="sources.cloudsaver.passwordInput" type="password" show-password placeholder="请输入新密码" />
        </el-form-item>
        <el-form-item label="Token（自动维护）">
          <el-input v-model="sources.cloudsaver.token" disabled placeholder="自动登录后会写入 token" />
        </el-form-item>
      </template>
    </el-form>
    <div class="manage-note">用于任务搜索和自动换链。<span v-if="selectedSource === 'cloudsaver'">密码不回显，留空不修改。</span></div>
  </section>
</template>
