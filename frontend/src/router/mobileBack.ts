import { nextTick, onScopeDispose, watch } from 'vue'
import { createWebHistory, type Router } from 'vue-router'

type Layer = { back: () => void; depth: number }
export const mobile = window.matchMedia('(max-width: 767px), (pointer: coarse) and (max-width: 1024px)')
const layers: Layer[] = []
const history = createWebHistory()
let navigating = false
let moving: Promise<void> | undefined
let arrived: (() => void) | undefined
let queued = false

function depth() {
  const value = history.state?.cloudDepth
  return typeof value === 'number' && value > 0 && history.state.back === history.location ? value : 0
}

function rewind(count: number) {
  if (moving || !count) return moving
  moving = new Promise<void>(resolve => { arrived = resolve })
  history.go(-count)
  return moving
}

// Same-URL entries belong to live UI layers, never to saved form data.
function reconcile() {
  queued = false
  if (navigating || moving) return
  // A deep initial folder must not exhaust mobile browsers' history write limit.
  const target = mobile.matches ? Math.min(24, layers.reduce((n, layer) => n + layer.depth, 0)) : 0
  const current = depth()
  if (current > target) return void rewind(current - target)
  for (let i = current; i < target; i++) history.push(history.location, { cloudDepth: i + 1 })
}

function scheduleSync() {
  if (queued) return
  queued = true
  void nextTick(reconcile)
}

export function useBackStep(active: () => boolean | number, back: () => void) {
  const layer: Layer = { back, depth: 0 }
  function update(level: boolean | number) {
    const size = Math.max(0, Number(level) || 0)
    if (size === layer.depth) return
    if (!layer.depth && size) layers.push(layer)
    if (!size) {
      const index = layers.indexOf(layer)
      if (index !== -1) layers.splice(index, 1)
    }
    layer.depth = size
    scheduleSync()
  }
  watch(active, update, { immediate: true })
  onScopeDispose(() => update(0))
}

// Keep Vue Router's position and scroll bookkeeping, but skip routing for layer-only moves.
const listen = history.listen
history.listen = notify => listen((to, from, info) => {
  if (moving) {
    moving = undefined
    arrived?.()
    arrived = undefined
    if (to === from) return scheduleSync()
  }
  if (to !== from) return notify(to, from, info)
  if (info.delta < 0 && mobile.matches) layers.at(-1)?.back()
  scheduleSync()
})

export const appHistory = history

export function installMobileBack(router: Router) {
  router.beforeResolve(async (to, from) => {
    if (!from.matched.length || to.fullPath === from.fullPath || history.location !== from.fullPath) return
    // A link or auth redirect can race the close event of its drawer.
    navigating = true
    await moving
    await rewind(depth())
  })
  router.afterEach((to, from, failure) => {
    // A direct entry has no in-app predecessor for the system back gesture.
    if (!failure && mobile.matches && !history.state.back && to.path !== '/' &&
        to.matched[0]?.name === 'RootLayout' && (!from.matched.length || from.meta.public)) {
      const parent = to.name === 'DriveAccountAuth' ? 'DriveAccounts' : to.name === 'UserCreate' ? 'Users' : 'Dashboard'
      history.replace(router.hasRoute(parent) ? router.resolve({ name: parent }).fullPath : '/', { cloudDepth: 0 })
      history.push(to.fullPath)
    }
    if (!failure || navigating) {
      navigating = false
      scheduleSync()
    }
  })
  mobile.addEventListener('change', scheduleSync)
  return () => mobile.removeEventListener('change', scheduleSync)
}
