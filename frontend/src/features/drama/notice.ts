import { ElMessageBox } from 'element-plus'

// Dismissing a result is not a failure of the request that produced it.
export async function showTaskNotice(message: string, title: string, type: 'success' | 'warning' | 'error', confirmButtonText = '确定') {
  try {
    await ElMessageBox.alert(message, title, { type, confirmButtonText, closeOnPressEscape: true })
  } catch (reason) {
    if (reason !== 'cancel' && reason !== 'close') throw reason
  }
}
