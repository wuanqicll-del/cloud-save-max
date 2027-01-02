<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import { sizeExample, sizeHint } from '@/features/drama/sizes'
import type { DramaForm } from './dramaForm'
import type { useTaskTemplates } from './useTaskTemplates'
import RuleDate from './RuleDate.vue'

const props = defineProps<{
  state: Pick<DramaForm, 'aggregate' | 'addition' | 'pattern' | 'replace' | 'auto_update_shareurl'>
  resourceDrive: string | null
  hasRenameRule: boolean
  isTmdbRename: boolean
  rules: ReturnType<typeof useTaskTemplates>['rules']
}>()

function ruleSummary(keys: string[]) {
  const count = keys.filter(key => props.state.addition[key]).length
  return count ? `已设置 ${count} 项` : '未设置'
}
</script>

<template>
  <details class="drawer-form__section">
    <summary class="drawer-form__section-title">
      <CloudIcon name="search" :size="18" />搜索筛选
      <span class="section-summary">{{ ruleSummary(['search_filter', 'search_exclude', 'search_date_from', 'preferred_only', 'show_blocked']) }}</span>
      <CloudIcon class="section-arrow" name="chevron" :size="16" />
    </summary>
    <el-form-item label="搜索过滤词">
      <el-input v-model="state.addition.search_exclude" placeholder="用 | 分隔，如：预告|花絮">
        <template #append>
          <el-button @click="state.addition.search_exclude_mode = state.addition.search_exclude_mode === 'all' ? '' : 'all'">{{ state.addition.search_exclude_mode === 'all' ? '包含所有' : '包含任意' }}</el-button>
        </template>
      </el-input>
    </el-form-item>
    <el-form-item label="搜索筛选词">
      <el-input v-model="state.addition.search_filter" placeholder="用 | 分隔，如：4k|hdr">
        <template #append>
          <el-button @click="state.addition.search_filter_mode = state.addition.search_filter_mode === 'any' ? '' : 'any'">{{ state.addition.search_filter_mode === 'any' ? '包含任意' : '包含所有' }}</el-button>
        </template>
      </el-input>
    </el-form-item>
    <el-form-item label="搜索起始日期">
      <RuleDate v-model="state.addition.search_date_from" />
      <div class="drawer-form__hint">搜索结果发布时间早于此日期的将被过滤不显示</div>
    </el-form-item>
    <el-form-item v-if="!state.aggregate || resourceDrive === 'quark'" label="只看优选分享者">
      <el-switch v-model="state.addition.preferred_only" active-text="开启" inactive-text="关闭" />
      <div class="drawer-form__hint">开启后搜索结果只显示优选分享者的内容</div>
    </el-form-item>
    <el-form-item v-if="!state.aggregate || resourceDrive === 'quark'" label="显示屏蔽分享者">
      <el-switch v-model="state.addition.show_blocked" active-text="开启" inactive-text="关闭" />
      <div class="drawer-form__hint">开启后搜索结果和自动换链候选中会包含被屏蔽分享者的内容</div>
    </el-form-item>
  </details>

  <details class="drawer-form__section">
    <summary class="drawer-form__section-title">
      <CloudIcon name="filter" :size="18" />文件筛选
      <span class="section-summary">{{ ruleSummary(['filter_words', 'file_filter', 'min_size', 'file_min_date', 'filename_min_date']) }}</span>
      <CloudIcon class="section-arrow" name="chevron" :size="16" />
    </summary>
    <el-form-item label="关键词过滤">
      <el-select
        v-model="state.addition.filter_rule_name"
        placeholder="选择预设规则（可选）"
        clearable
        @visible-change="(v: boolean) => { if (v) rules.ensureFilterRules() }"
        @change="rules.onFilterRuleChange"
        style="width: 100%"
      >
        <el-option v-for="r in rules.filterRuleOptions" :key="r.name" :label="r.name" :value="r.name" />
      </el-select>
      <el-input
        v-model="state.addition.filter_words"
        placeholder="手动输入关键词，多个用 | 分隔"
        style="margin-top: 6px"
      />
      <div class="drawer-form__hint">文件名包含过滤词的文件不会被转存，选择预设规则会自动填入，也可手动修改</div>
    </el-form-item>
    <el-form-item label="关键词筛选">
      <el-input v-model="state.addition.file_filter" placeholder="用 | 分隔，如：4k|hdr">
        <template #append>
          <el-button @click="state.addition.file_filter_mode = state.addition.file_filter_mode === 'any' ? '' : 'any'">{{ state.addition.file_filter_mode === 'any' ? '包含任意' : '包含所有' }}</el-button>
        </template>
      </el-input>
      <div class="drawer-form__hint">只转存文件名包含关键词的文件，不包含的将被跳过</div>
    </el-form-item>
    <el-form-item label="最小文件大小">
      <el-input v-model="state.addition.min_size" :placeholder="sizeExample" />
      <div class="drawer-form__hint">{{ sizeHint }}预览显示候选档位，实际转存遇到缺集即停。</div>
    </el-form-item>
    <el-form-item label="文件时间过滤">
      <RuleDate v-model="state.addition.file_min_date" />
      <div class="drawer-form__hint">自动换链时跳过修改时间早于此日期的文件</div>
      <div style="margin-top: 8px;">
        <el-switch v-model="state.addition.auto_update_file_min_date" active-value="1" inactive-value="" />
        <span style="margin-left: 8px; font-size: 13px; color: var(--el-text-color-regular)">自动更新文件时间过滤</span>
      </div>
      <div class="drawer-form__hint">转存到影视最新集数时，自动将该文件的修改时间写入上方日期，后续只接受更新的文件</div>
    </el-form-item>
    <el-form-item label="文件名日期过滤">
      <RuleDate v-model="state.addition.filename_min_date" placeholder="选择起始日期，留空不启用" />
      <div class="drawer-form__hint">仅识别文件名开头的四位年份日期，如 20261029、2026-10-29。早于所选日期时跳过，无法识别时保留。</div>
    </el-form-item>
  </details>

  <details class="drawer-form__section">
    <summary class="drawer-form__section-title">
      <CloudIcon name="folder" :size="18" />文件夹筛选
      <span class="section-summary">{{ ruleSummary(['folder_exclude', 'folder_filter', 'folder_priority', 'dir_min_date']) }}</span>
      <CloudIcon class="section-arrow" name="chevron" :size="16" />
    </summary>
    <el-form-item label="文件夹过滤">
      <el-input v-model="state.addition.folder_exclude" placeholder="用 | 分隔，如：预告|花絮">
        <template #append>
          <el-button @click="state.addition.folder_exclude_mode = state.addition.folder_exclude_mode === 'all' ? '' : 'all'">{{ state.addition.folder_exclude_mode === 'all' ? '包含所有' : '包含任意' }}</el-button>
        </template>
      </el-input>
    </el-form-item>
    <el-form-item label="文件夹筛选">
      <el-input v-model="state.addition.folder_filter" placeholder="用 | 分隔，如：hdr|4k">
        <template #append>
          <el-button @click="state.addition.folder_filter_mode = state.addition.folder_filter_mode === 'any' ? '' : 'any'">{{ state.addition.folder_filter_mode === 'any' ? '包含任意' : '包含所有' }}</el-button>
        </template>
      </el-input>
    </el-form-item>
    <el-form-item label="文件夹优先级">
      <el-input v-model="state.addition.folder_priority" placeholder="用 | 分隔，如：d|4k">
        <template #append>
          <el-button @click="state.addition.folder_priority_mode = state.addition.folder_priority_mode === 'any' ? '' : 'any'">{{ state.addition.folder_priority_mode === 'any' ? '包含任意' : '包含所有' }}</el-button>
        </template>
      </el-input>
      <div class="drawer-form__hint">每个分享单独判断。有匹配时只用匹配目录及其子目录，即使为空也不回退。没有匹配时正常筛选。</div>
    </el-form-item>
    <el-form-item label="文件夹时间过滤">
      <RuleDate v-model="state.addition.dir_min_date" />
      <div class="drawer-form__hint">早于此日期的文件夹只跳过本层文件，继续检查子目录</div>
    </el-form-item>
  </details>

  <details class="drawer-form__section">
    <summary class="drawer-form__section-title">
      <CloudIcon name="edit" :size="18" />重命名设置
      <span v-if="rules.showMissingIssueHint" class="rename-warning" role="status">TMDB 无期数，请确认命名规则</span>
      <span v-else class="section-summary">{{ isTmdbRename ? 'TMDB 重命名' : hasRenameRule ? '按规则命名' : state.pattern || state.replace ? '待补全' : '未设置' }}</span>
      <CloudIcon class="section-arrow" name="chevron" :size="16" />
    </summary>
    <el-form-item label="命名模式">
      <el-radio-group v-model="state.addition.rename_mode">
        <el-radio-button value="">按规则命名</el-radio-button>
        <el-radio-button value="tmdb_rename">TMDB 重命名</el-radio-button>
      </el-radio-group>
      <div class="drawer-form__hint">
        TMDB 重命名：用 TMDB 最新一季的集表把「第N期 + 上/中/下」对照成集号，只处理过滤后剩下的文件；
        对不上的会跳过并在预览里说明原因。需先绑定 TMDB（综艺/剧集）。
      </div>
      <div v-if="state.addition.rename_mode === 'tmdb_rename'" class="drawer-form__hint">
        此模式下替换表达式生效：{TASKNAME}=任务名、{SXX}=季（S08）、{S}=季（8）、{E0}=集（补零）、{E}=集、{EXT}=后缀；
        还可用 {DATE}/{YEAR}/{PART} 等按原文件名解析。匹配表达式不生效。
      </div>
    </el-form-item>
    <el-form-item label="内置规则（可选）">
      <el-select
        v-model="rules.magicRegex.selectedKey"
        style="width: 100%"
        clearable
        :loading="rules.magicRegex.loading"
        placeholder="选择内置规则"
        @change="rules.applyMagicRule"
      >
        <el-option v-for="rule in rules.magicRegex.rules" :key="rule.key" :label="rule.label ? `${rule.label}（${rule.key}）` : rule.key" :value="rule.key" />
      </el-select>
      <div class="drawer-form__hint">选择后会把默认 pattern / replace 填入输入框，可继续修改。</div>
    </el-form-item>
    <el-form-item label="匹配表达式（pattern）" :class="{ 'drawer-form__item--disabled': isTmdbRename }">
      <el-input v-model="state.pattern" placeholder="$TV_REGEX 或正则表达式" :disabled="isTmdbRename" />
      <div v-if="isTmdbRename" class="drawer-form__hint">TMDB 重命名不使用匹配表达式，切换回“按规则命名”后可编辑</div>
      <div v-else-if="rules.activeMagicRule" class="drawer-form__hint">内置规则实际正则：{{ rules.activeMagicRule.pattern }}</div>
    </el-form-item>
    <el-form-item label="替换表达式（replace）">
      <el-input v-model="state.replace" placeholder="\1E\2.\3" />
    </el-form-item>
  </details>
</template>

<style scoped src="./drawerFields.css"></style>

<style scoped>
.rename-warning { margin-left: auto; max-width: 50%; color: var(--el-color-danger); font-size: 12px; font-weight: 550; }
.drawer-form__item--disabled :deep(.el-form-item__label) { color: var(--el-text-color-disabled); }
</style>
