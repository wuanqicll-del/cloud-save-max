export const sizeExample = '如：3g, 1.5g, 800m'
export const sizeHint = '单个大小可写 100m、2g 或 100MB。多档用逗号分隔，从最大值开始，未追平再降档。'

export function sizeError(value: unknown) {
  const text = String(value ?? '').trim()
  if (!text) return ''
  if (text.length > 256) return '最小文件大小最多 256 个字符'
  return text.split(/[,，]/).every(part => /^(?:\d+(?:\.\d*)?|\.\d+)\s*[kmgt]?b?$/i.test(part.trim()))
    ? '' : `最小文件大小格式错误，${sizeExample}`
}
