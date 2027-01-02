import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { ElMessage } from 'element-plus'

type ApiErrorBody = {
  code?: string
  message?: string
  detail?: string
}

export const http = axios.create({
  baseURL: '/api',
  timeout: 50000,
  withCredentials: true,
})

type SessionHooks = {
  readonly accessToken: string
  refreshForRetry: (url: string) => Promise<string> | undefined
  onForbidden: () => void
}

type RequestConfig = InternalAxiosRequestConfig & { _retry?: boolean; _networkRetries?: number }
const retryDelays = [200, 400]

function shouldRetry(config: RequestConfig) {
  const method = (config.method || 'get').toLowerCase()
  return method === 'get' || config.headers.get('X-Retryable') === '1'
}

function waitForRetry(ms: number, signal: RequestConfig['signal']) {
  return new Promise<void>((resolve, reject) => {
    function abort() {
      clearTimeout(timer)
      reject(new axios.CanceledError())
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener?.('abort', abort)
      resolve()
    }, ms)
    if (signal?.aborted) abort()
    else signal?.addEventListener?.('abort', abort, { once: true })
  })
}

export function installHttpInterceptors(session: SessionHooks) {
  http.interceptors.request.use((config) => {
    if (session.accessToken) config.headers.Authorization = `Bearer ${session.accessToken}`
    return config
  })

  http.interceptors.response.use(
    (res) => res,
    async (error: AxiosError<ApiErrorBody>) => {
      const status = error.response?.status
      const data = error.response?.data

      const originalConfig = error.config as RequestConfig | undefined
      if (axios.isCancel(error) || error.code === 'ERR_CANCELED' || originalConfig?.signal?.aborted) throw error
      const silentToast = Boolean(originalConfig?.headers.get('X-Silent-Toast'))

      if (status === 401 && originalConfig && !originalConfig._retry) {
        const refresh = session.refreshForRetry(originalConfig.url || '')
        if (refresh) {
          originalConfig._retry = true
          const token = await refresh
          if (originalConfig.signal?.aborted) throw new axios.CanceledError()
          originalConfig.headers.Authorization = `Bearer ${token}`
          return http.request(originalConfig)
        }
      }

      if (status === 403) {
        if (!silentToast) ElMessage.error(data?.message || '权限不足')
        session.onForbidden()
        return Promise.reject(error)
      }

      if (status && status >= 500) {
        if (!silentToast) ElMessage.error(data?.message || '服务异常')
        return Promise.reject(error)
      }

      if (!error.response) {
        // Replays pass through this interceptor again; the budget belongs to the request.
        const attempt = originalConfig?._networkRetries ?? 0
        const delay = retryDelays[attempt]
        if (originalConfig && delay !== undefined && shouldRetry(originalConfig)) {
          originalConfig._networkRetries = attempt + 1
          await waitForRetry(delay, originalConfig.signal)
          return http.request(originalConfig)
        }
        if (!silentToast) ElMessage.error('网络异常')
        return Promise.reject(error)
      }

      if (data?.message) {
        if (!silentToast) ElMessage.error(data.message)
      }

      return Promise.reject(error)
    },
  )
}
