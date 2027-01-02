import axios from 'axios'
import type { Router } from 'vue-router'

import { http, installHttpInterceptors } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

export function installHttpSession(router: Router) {
  const auth = useAuthStore()
  let refreshing: Promise<string> | undefined

  async function refreshToken() {
    try {
      // Use the bare client so a failed refresh cannot enter its own retry path.
      const { data } = await axios.post<{ access_token: string }>('/api/auth/refresh', {}, {
        withCredentials: true,
        timeout: http.defaults.timeout,
      })
      auth.setAccessToken(data.access_token)
      return data.access_token
    } catch (error) {
      auth.clear()
      const route = router.currentRoute.value
      if (route.path !== '/login') router.replace({ path: '/login', query: { redirect: route.fullPath } })
      throw error
    } finally {
      refreshing = undefined
    }
  }

  installHttpInterceptors({
    get accessToken() { return auth.accessToken },
    refreshForRetry(url) {
      if (!auth.accessToken || url.includes('/auth/login') || url.includes('/auth/refresh')) return
      refreshing ??= refreshToken()
      return refreshing
    },
    onForbidden() {
      if (router.currentRoute.value.path !== '/403') router.replace('/403')
    },
  })
}
