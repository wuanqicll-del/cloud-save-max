export const sizeExample = '如：3g, 1.5g, 800m'
export const sizeHint = '多档用逗号分隔，如 3g, 2g, 800m。每集选能达到的最高档，低于最低档则跳过。'

export function sizeError(value: unknown) {
  const text = String(value ?? '').trim()
  if (!text) return ''
  if (text.length > 256) return '最小文件大小最多 256 个字符'
  return text.split(/[,，]/).every(part => /^(?:\d+(?:\.\d*)?|\.\d+)\s*[kmgt]?b?$/i.test(part.trim()))
    ? '' : `最小文件大小格式错误，${sizeExample}`
}
