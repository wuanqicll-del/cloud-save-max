export function endpointText(ep: { type: string; path: string } | null | undefined) {
  if (!ep) return '-'
  const tp = String(ep.type || '').trim() || '-'
  const p = String(ep.path || '').trim() || '-'
  return `${tp}:${p}`
}

export function modeText(mode: string) {
  return mode === 'two_way' ? '双向' : '单向'
}

export function filePercent(done: number, total: number) {
  const value = Number(total) > 0 ? Math.floor((Number(done) || 0) / Number(total) * 100) : 0
  return Math.max(0, Math.min(100, value))
}
