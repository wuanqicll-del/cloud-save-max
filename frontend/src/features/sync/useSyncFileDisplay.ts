import { useTemplateRef } from 'vue'

import type { SyncFileEvent } from './useSyncExecutionFiles'

function parsePercentMessage(value: unknown) {
  const s = String(value || '').trim()
  if (!s.endsWith('%')) return null
  const raw = s.slice(0, -1).trim()
  const n = Number(raw)
  if (!Number.isFinite(n)) return null
  return Math.max(0, Math.min(100, n))
}

function fileEventRank(item: SyncFileEvent, pct: number | null) {
  const st = String(item?.status || '')
  if (st === 'syncing' && pct != null) return 0
  if (st === 'syncing') return 1
  if (st === 'failed') return 2
  if (st === 'pending') return 3
  if (st === 'success') return 4
  if (st === 'skipped') return 5
  return 9
}

export function useSyncFileDisplay(runFileStats: { events: SyncFileEvent[] }) {
  const runFileTreeRef = useTemplateRef<{ setExpandedKeys?: (keys: string[]) => void }>('runFileTreeRef')
  const runFileTreeExpandedKeys = ref<string[]>([])

  const runFileEventsSorted = computed(() => {
    const rows = runFileStats.events || []
    const indexed = rows.map((it, idx) => {
      const pct = parsePercentMessage(it?.message)
      return { it, idx, rank: fileEventRank(it, pct), pct: pct ?? -1 }
    })
    indexed.sort((a, b) => {
      if (a.rank !== b.rank) return a.rank - b.rank
      if (a.rank === 0 && a.pct !== b.pct) return b.pct - a.pct
      return a.idx - b.idx
    })
    return indexed.map((x) => x.it)
  })

  const runFileTreeData = computed(() => {
    const allPaths = runFileStats.events.map((e) => String(e.path || '')).filter(Boolean)
    const allLocal = allPaths.length > 0 && allPaths.every((p) => p === 'data/sync' || p.startsWith('data/sync/'))
    const rootLabel = allLocal ? '/data/sync' : '/'
    const stripPrefix = allLocal ? 'data/sync/' : ''

    const root: any[] = []
    const dirMap = new Map<string, any>()

    function ensureDir(path: string) {
      const key = path || rootLabel
      const hit = dirMap.get(key)
      if (hit) return hit
      const split = path.lastIndexOf('/')
      const label = path ? path.slice(split + 1) : rootLabel
      const node = { key: `dir:${key}`, kind: 'dir', label, children: [] as any[] }
      dirMap.set(key, node)
      if (!path) {
        root.push(node)
        return node
      }
      const parentPath = split < 0 ? '' : path.slice(0, split)
      const parent = ensureDir(parentPath)
      parent.children.push(node)
      return node
    }

    ensureDir('')

    for (const e of runFileStats.events) {
      let p = String(e.path || '').replace(/^\/+/, '')
      if (stripPrefix && p.startsWith(stripPrefix)) p = p.slice(stripPrefix.length)
      const segs = p.split('/').filter(Boolean)
      const fileName = segs.pop() || String(e.path || '')
      const dirPath = segs.join('/')
      const dir = ensureDir(dirPath)
      dir.children.push({
        key: `file:${e.path}`,
        kind: 'file',
        label: fileName,
        status: e.status,
      })
    }

    return root
  })

  watch(() => runFileStats.events, () => {
    runFileTreeExpandedKeys.value = []
  }, { flush: 'sync' })

  watch(
    () => runFileTreeData.value,
    (rows) => {
      const firstKey = (Array.isArray(rows) && rows[0] && (rows[0] as any).key) ? String((rows[0] as any).key) : ''
      if (firstKey && runFileTreeExpandedKeys.value.length === 0) {
        runFileTreeExpandedKeys.value = [firstKey]
      }
      nextTick(() => {
        runFileTreeRef.value?.setExpandedKeys?.(runFileTreeExpandedKeys.value)
      })
    },
    { deep: true },
  )

  function onRunFileTreeExpand(data: any) {
    const key = String(data?.key || '')
    if (!key) return
    const set = new Set(runFileTreeExpandedKeys.value)
    set.add(key)
    runFileTreeExpandedKeys.value = Array.from(set)
  }

  function onRunFileTreeCollapse(data: any) {
    const key = String(data?.key || '')
    if (!key) return
    runFileTreeExpandedKeys.value = runFileTreeExpandedKeys.value.filter((k) => k !== key)
  }

  return {
    runFileEventsSorted, runFileTreeData, runFileTreeExpandedKeys,
    onRunFileTreeExpand, onRunFileTreeCollapse,
  }
}
