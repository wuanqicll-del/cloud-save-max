import { inject, provide, shallowRef, ref, type InjectionKey } from 'vue'
import { fetchCapacityOverview, type CapacityOverview } from '@/features/dashboard/api'
import type { DriveAccountItem } from '@/features/drives/types'

function createOverview() {
  const dramaCount = ref<number>()
  const capacity = shallowRef<CapacityOverview>()
  const capacityLoading = ref(false)
  const primary = shallowRef<DriveAccountItem>()
  let pending: Promise<void> | null = null

  function setAccounts(accounts: DriveAccountItem[]) {
    primary.value = accounts.find(item => item.enabled && item.is_default && item.used_space != null && item.total_space)
  }

  function loadCapacity() {
    if (pending) return pending
    capacityLoading.value = true
    pending = fetchCapacityOverview().then((data) => {
      capacity.value = data
      setAccounts(data.accounts)
    }).finally(() => {
      capacityLoading.value = false
      pending = null
    })
    return pending
  }

  function setDramaCount(value: number) { dramaCount.value = value }
  return { dramaCount, setDramaCount, capacity, capacityLoading, loadCapacity, setAccounts, primary }
}

const overviewKey: InjectionKey<ReturnType<typeof createOverview>> = Symbol('overview')

export function provideOverview() {
  const overview = createOverview()
  provide(overviewKey, overview)
  return overview
}

export function useOverview() {
  const overview = inject(overviewKey)
  if (!overview) throw new Error('Missing app layout')
  return overview
}
