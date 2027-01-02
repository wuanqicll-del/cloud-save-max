export function fmtTime(value?: string | null) {
  if (!value) return '-'
  const s = String(value)
  const hasTz = /([zZ]|[+-]\d{2}:\d{2})$/.test(s)
  const d = new Date(hasTz ? s : `${s}Z`)
  if (Number.isNaN(d.getTime())) return String(value)
  return d.toLocaleString()
}
