import { useAuthStore } from '@/stores/auth'

export function postTaskStream(url: string, signal: AbortSignal) {
  const { accessToken } = useAuthStore()
  const headers: Record<string, string> = {}
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  return fetch(url, { method: 'POST', headers, signal })
}

function parseEvent(block: string) {
  let eventType = ''
  const lines: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) eventType = line.slice(6).trim()
    if (line.startsWith('data:')) lines.push(line.slice(5).trimStart())
  }
  const body = lines.join('\n')
  let data = null
  try {
    if (body) data = JSON.parse(body)
  } catch {
    data = null
  }
  return { eventType, data }
}

export async function* readTaskEvents(response: Response) {
  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(text || `HTTP ${response.status}`)
  }
  const reader = response.body?.getReader()
  if (!reader) throw new Error('响应不支持流式读取')
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      // A CRLF pair may span two network chunks.
      buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, '\n')
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() || ''
      for (const block of blocks) {
        if (!block.trim()) continue
        const event = parseEvent(block)
        if (event.eventType) yield event
      }
    }
  } finally {
    reader.releaseLock()
  }
}
