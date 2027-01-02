import { getCurrentInstance, inject, provide, ref, toValue, watch, type App, type InjectionKey, type MaybeRefOrGetter } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useBackStep } from '@/router/mobileBack'

type Folder = { depth: () => number; up: () => void }
const directory: InjectionKey<Folder> = Symbol('directory')
type Leave = (close: () => void) => void
const drawerEditor: InjectionKey<Leave> = Symbol('drawerEditor')
const dialogEditor: InjectionKey<Leave> = Symbol('dialogEditor')

export function useDirectoryBack(depth: Folder['depth'], up: Folder['up']) {
  provide(directory, { depth, up })
}

export function useEditorBack(open: () => boolean, state: MaybeRefOrGetter<object | string>, busy: () => boolean, kind: 'drawer' | 'dialog' = 'drawer') {
  let original = ''
  let version = 0
  watch(open, visible => {
    version++
    original = visible ? JSON.stringify(toValue(state)) : ''
  }, { flush: 'post', immediate: true })
  provide(kind === 'drawer' ? drawerEditor : dialogEditor, close => {
    if (busy()) return
    if (original === JSON.stringify(toValue(state))) return close()
    const request = version
    void ElMessageBox.confirm('当前修改尚未保存，确定放弃并返回？', '放弃修改', {
      confirmButtonText: '放弃修改', cancelButtonText: '继续编辑', type: 'warning', confirmButtonClass: 'el-button--danger',
    }).then(() => {
      if (request === version && open() && !busy()) close()
    }).catch(() => {})
  })
}

// Element Plus exposes handleClose on both teleported dialogs and drawers. Use the
// component lifecycle instead of DOM order so nested panels retain their owners.
function registerPanel(drawer: boolean) {
  const instance = getCurrentInstance()!
  const panel = instance.exposed as { handleClose?: () => void } | null
  const folder = drawer ? undefined : inject(directory, undefined)
  const leave = inject(drawer ? drawerEditor : dialogEditor, undefined)
  const closing = ref(false)
  watch(() => instance.props.modelValue, () => { closing.value = false })
  function close() {
    if (!panel?.handleClose || !instance.props.modelValue || instance.isUnmounted) return
    closing.value = true
    panel.handleClose()
  }
  useBackStep(() => instance.props.modelValue && !closing.value ? 1 + (folder?.depth() || 0) : 0, () => {
    if (instance.props.closeOnPressEscape === false) return
    if (folder) return folder.depth() ? folder.up() : close()
    if (leave) leave(close)
    else close()
  })
}

export function installMobileLayers(app: App) {
  app.use(ElMessageBox)
  app.mixin({
    created() {
      const name = this.$options.name
      if (name === 'ElDialog' || name === 'ElDrawer') registerPanel(name === 'ElDrawer')
      if (name === 'ElMessageBox') {
        const box = this as unknown as { visible: boolean; closeOnPressEscape: boolean; handleClose: () => void }
        useBackStep(() => box.visible, () => { if (box.closeOnPressEscape) box.handleClose() })
      }
      if (name === 'ElSelect') {
        const select = this as unknown as { expanded: boolean; handleEsc: () => void }
        useBackStep(() => select.expanded, () => select.handleEsc())
      }
    },
  })
}
