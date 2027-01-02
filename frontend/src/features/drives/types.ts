import type { ConfigFieldItem } from '@/types/configField'

export type DriveTypeItem = {
  code: string
  drive_name: string
  class_name: string
  config_format: 'raw' | 'kv'
  default_config: Record<string, any>
  config_fields: ConfigFieldItem[]
}

export type DriveAccountProfile = {
  drive_type?: string
  drive_name?: string
  nickname?: string
  username?: string
  used_space?: number | null
  total_space?: number | null
  member_type?: string | null
  member_status?: string | Record<string, any> | null
  raw?: Record<string, any> | null
}

export type DriveAccountItem = {
  id: number
  name: string
  drive_type: string
  config: Record<string, any>
  profile: DriveAccountProfile
  enabled: boolean
  is_default: boolean
  capacity_warning_threshold: number
  used_space?: number | null
  total_space?: number | null
  usage_ratio?: number | null
  runtime_status?: string | null
  probe_fail_count?: number | null
  last_checked_at?: string | null
  profile_updated_at?: string | null
  last_error?: string | null
  created_at: string
  updated_at: string
}

export type DriveBrowseItem = {
  fid: string
  name: string
  is_dir: boolean
  updated_at?: any | null
  size?: number | null
  include_items?: number | null
  file_name?: string | null
  dir?: boolean | null
}

export type DriveBrowsePath = {
  fid: string
  name: string
}

export type DriveBrowseResponse = {
  account_name: string
  drive_type?: string | null
  dir_path: string
  exists: boolean
  pdir_fid?: string | null
  items: DriveBrowseItem[]
  paths?: DriveBrowsePath[]
}
