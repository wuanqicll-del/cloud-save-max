const statusLabels: Record<string, string> = {
  running: '运行中', success: '已完成', failed: '失败', aborted: '已停止', skipped: '已跳过',
  syncing: '同步中', pending: '等待中', unknown: '状态未知',
}

export function statusText(status?: string | null) {
  return status ? statusLabels[status] || status : '未执行'
}
