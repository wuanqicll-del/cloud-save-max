<script setup lang="ts">
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import CloudBrand from '@/components/CloudBrand.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const errorMessage = ref('')
const form = reactive({
  username: '',
  password: '',
})

function submitOnEnter(event: KeyboardEvent) {
  if (event.isComposing || !(event.target instanceof HTMLInputElement)) return
  event.preventDefault()
  void handleSubmit()
}

async function handleSubmit() {
  if (loading.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    await auth.login(form.username, form.password)
    ElMessage.success('登录成功')
    router.replace(String(route.query.redirect || '/'))
  } catch (error) {
    if (axios.isAxiosError(error)) {
      errorMessage.value =
        error.response?.data?.message || (error.response ? '登录失败，请检查账号状态' : '网络异常，请确认后端服务已启动')
    } else {
      errorMessage.value = '登录异常，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="login-card glass-panel">
      <div class="login-banner"><CloudBrand /></div>
      <el-form label-position="top" size="large" @submit.prevent="handleSubmit" @keydown.enter="submitOnEnter">
        <h1>登录</h1>
        <el-alert
          v-if="errorMessage"
          :title="errorMessage"
          type="error"
          show-icon
          :closable="false"
          style="margin-bottom: 16px"
        />
        <el-form-item label="用户名">
          <el-input v-model="form.username" autocomplete="username" placeholder="请输入用户名" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" autocomplete="current-password" type="password" placeholder="请输入密码" show-password />
        </el-form-item>
        <el-button class="login-submit" type="primary" :loading="loading" native-type="submit">
          登录
        </el-button>
      </el-form>
    </section>
  </main>
</template>

<style scoped>
.login-page { display: grid; min-height: 100dvh; place-items: center; padding: 20px; }
.login-card { width: min(100%, 424px); box-shadow: var(--panel-shadow-hover); overflow: hidden; animation: island-in .22s var(--island-ease); }
.login-banner {
  padding: 23px 27px; height: 147px; background: linear-gradient(145deg, #17131ee8, transparent 63%), url('@/assets/twilight.svg') right bottom / cover;
  --ink: #fffaf6; --accent: #ffad74; --tint: #42291ee6;
}
.el-form { padding: 26px 32px 35px; }
h1 { font-size: 24px; margin: 0 0 17px; }
.login-submit { width: 100%; margin-top: 9px; }
@media (max-width: 480px) {
  .login-banner { height: 126px; padding: 17px 21px; }
  .el-form { padding: 20px 22px 26px; }
}
</style>
