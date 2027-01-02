import type { Router } from 'vue-router'
import { mobile } from './mobileBack'

// Native gestures own the edge when available. Only complete a swipe the browser left to the page.
export function installEdgeBack(router: Router) {
  let start: { x: number; y: number; time: number } | undefined
  let timer: number | undefined
  function cancel() {
    start = undefined
    window.clearTimeout(timer)
  }
  function begin(event: TouchEvent) {
    cancel()
    const touch = event.touches[0]
    if (event.touches.length !== 1 || !touch || touch.clientX > 24 || event.defaultPrevented) return
    if (!mobile.matches) return
    if (!(event.target instanceof Element) || event.target.closest('input, textarea, select, [contenteditable], [role="slider"], .el-slider')) return
    for (let el: Element | null = event.target; el && el !== document.body; el = el.parentElement) {
      if (el.scrollWidth > el.clientWidth && /auto|scroll/.test(getComputedStyle(el).overflowX)) return
    }
    start = { x: touch.clientX, y: touch.clientY, time: event.timeStamp }
  }
  function move(event: TouchEvent) {
    const touch = event.touches[0]
    if (!start || !touch) return
    const dx = touch.clientX - start.x
    if (event.touches.length !== 1 || dx < -6 || Math.abs(touch.clientY - start.y) > Math.max(12, dx * .55)) cancel()
  }
  function end(event: TouchEvent) {
    const touch = event.changedTouches[0]
    const origin = start
    start = undefined
    if (!touch || !origin || event.defaultPrevented || event.timeStamp - origin.time > 850) return
    const dx = touch.clientX - origin.x
    if (dx < 68 || Math.abs(touch.clientY - origin.y) > dx * .45) return
    const state = window.history.state
    if (!state?.back || state.current !== router.currentRoute.value.fullPath) return
    timer = window.setTimeout(() => {
      if (window.history.state?.position === state.position && !document.hidden) router.back()
    }, 180)
  }
  const options = { passive: true, capture: true }
  window.addEventListener('touchstart', begin, options)
  window.addEventListener('touchmove', move, options)
  window.addEventListener('touchend', end, options)
  window.addEventListener('touchcancel', cancel, options)
  window.addEventListener('popstate', cancel, true)
  window.addEventListener('pagehide', cancel)
  return () => {
    cancel()
    window.removeEventListener('touchstart', begin, true)
    window.removeEventListener('touchmove', move, true)
    window.removeEventListener('touchend', end, true)
    window.removeEventListener('touchcancel', cancel, true)
    window.removeEventListener('popstate', cancel, true)
    window.removeEventListener('pagehide', cancel)
  }
}
