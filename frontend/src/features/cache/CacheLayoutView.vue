<script setup lang="ts">
import PageHeading from '@/components/PageHeading.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import '@/styles/management.css'

const current = useTemplateRef<{ refresh: () => Promise<void>; busy: boolean }>('current')
const sections = [
  { name: 'CacheTMDB', title: 'TMDB 详情' },
  { name: 'CacheShareLinks', title: '分享链接' },
  { name: 'CacheProxyImage', title: '代理图片' },
]
</script>

<template>
  <div class="shell-page">
    <PageHeading title="缓存管理">
      <template #actions>
        <el-button :loading="current?.busy" aria-label="刷新当前缓存" @click="current?.refresh()">
          <CloudIcon v-if="!current?.busy" name="sync" :size="17" /><span class="action-label">刷新</span>
        </el-button>
      </template>
    </PageHeading>

    <nav class="cache-nav" aria-label="缓存类别">
      <RouterLink v-for="section in sections" :key="section.name" :to="{ name: section.name }" exact-active-class="is-current">
        {{ section.title }}
      </RouterLink>
    </nav>

    <RouterView v-slot="{ Component }">
      <component :is="Component" ref="current" />
    </RouterView>
  </div>
</template>

<style scoped>
.cache-nav {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  width: min(100%, 390px);
  border-radius: 12px;
  background: var(--el-fill-color);
  padding: 4px;
}
.cache-nav a {
  padding: 9px 4px;
  border-radius: 9px;
  font-size: 14px;
  color: var(--text-secondary);
  text-align: center;
  text-decoration: none;
  transition: background-color 160ms var(--island-ease);
}
.cache-nav a:hover {
  color: var(--accent);
}
.cache-nav .is-current {
  font-weight: 650;
  color: var(--accent);
  background: var(--panel-bg);
  box-shadow: 0 1px 3px rgb(22 68 60 / 10%);
}
@media (max-width: 767px) {
  .cache-nav {
    width: 100%;
  }
  .cache-nav a {
    font-size: 13px;
  }
}
</style>
