import { createApp } from 'vue'
import 'element-plus/dist/index.css'
import './style.css'
import App from './App.vue'
import { createPinia } from 'pinia'
import { installHttpSession } from './features/auth/httpSession'
import { router } from './router'
import { inputBlurOnEnterPlugin } from './plugins/inputBlur'
import { installMobileLayers } from './plugins/mobileLayers'
import { installTheme } from './layouts/theme'

const app = createApp(App)
installTheme(app)
installMobileLayers(app)
app.use(createPinia())
installHttpSession(router)
app.use(router)
app.use(inputBlurOnEnterPlugin)
app.mount('#app')
