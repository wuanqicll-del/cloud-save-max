export type AggregateDefaults = {
  quark: string
  drive115: string
  transit: string
  library_source: string
  library_target: string
  delete_download: boolean
  delete_upload: boolean
  delete_library: boolean
}

export type OpenListConfig = {
  url?: string | null
  has_token: boolean
  aggregate_defaults: AggregateDefaults
}
