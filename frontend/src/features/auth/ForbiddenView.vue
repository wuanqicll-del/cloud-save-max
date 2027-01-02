<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <main class="forbidden">
    <el-result class="glass-panel" title="无权访问" sub-title="当前账号缺少访问此页面所需的权限。">
      <template #icon><span>403</span></template>
      <template #extra>
        <el-button type="primary" @click="router.push('/')">返回首页</el-button>
      </template>
    </el-result>
  </main>
</template>

<style scoped>
.forbidden { display: grid; place-items: center; padding: 20px; min-height: 100dvh; }
.el-result { width: min(100%, 420px); padding-inline: 16px; }
span { font-weight: 740; color: var(--accent); font-size: 52px; }
</style>
