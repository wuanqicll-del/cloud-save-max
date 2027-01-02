<script setup lang="ts">
import { useRoute, useRouter, type RouteRecordRaw } from 'vue-router'
import { resetDynamicRoutes } from '@/router'
import { useAuthStore } from '@/stores/auth'
import { formatBytes } from '@/features/drives/capacity'
import CloudBrand from '@/components/CloudBrand.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import { provideOverview } from './overview'
import { setTheme, themeMode, themes } from './theme'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const more = ref(false)
const { dramaCount, primary, loadCapacity } = provideOverview()
const version = 'v27.1.3.01'
const project = 'https://github.com/wuanqicll-del/cloud-save-max'
const navigation = [
  ['Dashboard', 'dash', '概览', '概览'], ['DramaTasks', 'show', '追剧任务', '追剧'],
  ['SyncTasks', 'sync', '同步任务', '同步'], ['MediaDiscover', 'compass', '影视发现', '发现'],
  ['DriveAccounts', 'cloud', '网盘账号'], ['Plugins', 'plugin', '插件中心'],
  ['Notifications', 'bell', '通知配置'], ['CacheManagement', 'disk', '缓存管理'],
  ['Users', 'user', '用户管理'], ['AuditLogs', 'logs', '审计日志'], ['SystemSettings', 'settings', '系统设置'],
] as const
const links = computed(() => navigation.flatMap(([name, icon, label, short]) => {
  const match = auth.menuRoutes.find(item => item.name === name)
  if (!match) return []
  const path = `/${match.path}`
  const active = route.path === path || (path !== '/' && route.path.startsWith(path + '/'))
  return [{ name, icon, label, short, path, active }]
}))
const workspace = computed(() => links.value.filter(item => item.short))
const manage = computed(() => links.value.filter(item => !item.short))
const topLinks = computed(() => links.value.filter(item => item.short || item.name === 'DriveAccounts'))
const adminLinks = computed(() => manage.value.filter(item => !['DriveAccounts', 'SystemSettings'].includes(item.name)))
const settings = computed(() => manage.value.find(item => item.name === 'SystemSettings'))
const hasDrives = computed(() => manage.value.some(item => item.name === 'DriveAccounts'))
const moreActive = computed(() => more.value || manage.value.some(item => item.active))
const roleText = computed(() => auth.roles.map(role => role === 'admin' ? '管理员' : role).join(' / ') || '已登录')

function routeNames(routes: RouteRecordRaw[]): string[] {
  return routes.flatMap(item => [typeof item.name === 'string' ? item.name : '', ...routeNames(item.children || [])].filter(Boolean))
}

async function logout() {
  const names = routeNames(auth.dynamicRoutes)
  more.value = false
  try {
    await auth.logout()
  } finally {
    resetDynamicRoutes(names)
    await router.replace('/login')
  }
}

watch(() => route.path, () => { more.value = false })

const desktop = window.matchMedia('(min-width: 1081px)')
function loadDesktopCapacity() {
  if (desktop.matches && hasDrives.value && !['Dashboard', 'DriveAccounts', 'DramaTasks'].includes(String(route.name))) {
    void loadCapacity().catch(() => {})
  }
}
onMounted(() => {
  loadDesktopCapacity()
  desktop.addEventListener('change', loadDesktopCapacity)
})
onBeforeUnmount(() => desktop.removeEventListener('change', loadDesktopCapacity))
</script>

<template>
  <div class="app-shell">
    <header class="app-header">
      <div class="header-inner">
        <router-link to="/" class="header-brand" aria-label="CloudSave MAX 概览"><CloudBrand /></router-link>
        <nav class="header-nav" aria-label="站点导航">
          <router-link v-for="link in topLinks" :key="link.name" class="header-link" :class="{ selected: link.active }"
                       :to="link.path" :title="link.name === 'DramaTasks' && dramaCount != null ? `追剧任务 · ${dramaCount}` : link.label">
            {{ link.label }}
          </router-link>
          <el-dropdown v-if="adminLinks.length" trigger="click" placement="bottom-start" popper-class="account-menu">
            <button type="button" class="header-link" :class="{ selected: adminLinks.some(item => item.active) }">
              管理<CloudIcon name="down" :size="14" />
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-for="link in adminLinks" :key="link.name" :class="{ chosen: link.active }" @click="router.push(link.path)">
                  <CloudIcon :name="link.icon" :size="17" />{{ link.label }}
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </nav>
        <div id="page-tools" />
        <router-link v-if="settings" class="icon-button header-settings" :class="{ selected: settings.active }" :to="settings.path" :title="settings.label" :aria-label="settings.label">
          <CloudIcon name="settings" :size="21" />
        </router-link>
        <el-dropdown trigger="click" placement="bottom-end" popper-class="account-menu">
          <button type="button" class="account-menu-trigger" aria-label="个人菜单" :title="auth.user?.username">
            <i class="sunset-avatar" aria-hidden="true" />
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item disabled class="profile-caption">{{ auth.user?.username }} · {{ roleText }}</el-dropdown-item>
              <el-dropdown-item v-if="primary && hasDrives" @click="router.push('/extensions/drives')">
                <span class="profile-space" :title="primary.name">
                  <strong>主网盘空间</strong>
                  <el-progress v-if="primary.total_space" :percentage="Math.min(100, Math.max(0, (primary.used_space || 0) / primary.total_space * 100))" :stroke-width="4" :show-text="false" />
                  <span>{{ formatBytes(primary.used_space) }} / {{ formatBytes(primary.total_space) }}</span>
                </span>
              </el-dropdown-item>
              <el-dropdown-item v-for="item in themes" :key="item.value" class="theme-option" :class="{ chosen: themeMode === item.value }" @click="setTheme(item.value)">
                <CloudIcon :name="item.icon" :size="17" />{{ item.label }}<CloudIcon v-if="themeMode === item.value" name="check" :size="16" />
              </el-dropdown-item>
              <el-dropdown-item divided><a :href="project" target="_blank" rel="noopener noreferrer"><CloudIcon name="external" :size="17" />GitHub · {{ version }}</a></el-dropdown-item>
              <el-dropdown-item divided @click="logout"><CloudIcon name="logout" :size="17" />退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <main class="app-content"><router-view /></main>

    <nav class="app-dock" aria-label="底部导航">
      <router-link v-for="link in workspace" :key="link.name" :to="link.path" :class="{ selected: link.active && !more }">
        <CloudIcon :name="link.name === 'Dashboard' ? 'home' : link.icon" :size="22" />{{ link.short }}
      </router-link>
      <button type="button" :class="{ selected: moreActive }" :aria-expanded="more" @click="more = !more">
        <CloudIcon name="grid" :size="21" />更多
      </button>
    </nav>
    <el-drawer v-model="more" class="mobile-menu" title="更多" direction="btt" size="auto" append-to-body>
      <div class="mobile-user"><i class="sunset-avatar" /><span>{{ auth.user?.username }}<small>{{ roleText }}</small></span>
      </div>
      <div class="mobile-theme" role="group" aria-label="外观">
        <button v-for="item in themes" :key="item.value" type="button" :aria-pressed="themeMode === item.value" @click="setTheme(item.value)">
          <CloudIcon :name="item.icon" :size="16" />{{ item.label }}
        </button>
      </div>
      <nav v-if="manage.length" class="mobile-links" aria-label="管理">
        <router-link v-for="link in manage" :key="link.name" :to="link.path" :class="{ selected: link.active }" @click="more = false">
          <CloudIcon :name="link.icon" :size="21" />{{ link.label }}
        </router-link>
      </nav>
      <div class="mobile-menu-end">
        <a :href="project" target="_blank" rel="noopener noreferrer">GitHub · {{ version }} <CloudIcon name="external" :size="14" /></a>
        <el-button text type="danger" @click="logout">退出登录</el-button>
      </div>
    </el-drawer>
  </div>
</template>
