<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'

import type { FilterWordRule } from './filters'

defineProps<{ canWrite: boolean }>()

const filterRules = reactive({
  loading: false,
  rules: [] as FilterWordRule[],
  dialogVisible: false,
  editIndex: -1,
  form: { name: '', keywords: '' },
})

async function loadFilterRules() {
  filterRules.loading = true
  try {
    const { fetchFilterRules } = await import('./filters')
    filterRules.rules = await fetchFilterRules()
  } finally {
    filterRules.loading = false
  }
}

function openFilterRuleDialog(index: number) {
  if (index >= 0) {
    filterRules.editIndex = index
    filterRules.form = { ...filterRules.rules[index] }
  } else {
    filterRules.editIndex = -1
    filterRules.form = { name: '', keywords: '' }
  }
  filterRules.dialogVisible = true
}

async function saveFilterRule() {
  const name = filterRules.form.name.trim()
  if (!name) return ElMessage.warning('请输入名称')
  const rules = [...filterRules.rules]
  if (filterRules.editIndex >= 0) {
    rules[filterRules.editIndex] = { ...filterRules.form }
  } else {
    if (rules.some((r) => r.name === name)) return ElMessage.warning('名称已存在')
    rules.push({ ...filterRules.form })
  }
  try {
    const { saveFilterRules } = await import('./filters')
    filterRules.rules = await saveFilterRules(rules)
    filterRules.dialogVisible = false
    ElMessage.success('已保存')
  } catch { ElMessage.error('保存失败') }
}

async function deleteFilterRule(index: number) {
  const name = filterRules.rules[index]?.name || ''
  await ElMessageBox.confirm(`确定删除过滤词规则「${name}」？`, '删除确认', { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' })
  const rules = filterRules.rules.filter((_, i) => i !== index)
  try {
    const { saveFilterRules } = await import('./filters')
    filterRules.rules = await saveFilterRules(rules)
    ElMessage.success('已删除')
  } catch { ElMessage.error('删除失败') }
}

defineExpose({ load: loadFilterRules })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <div>关键词过滤规则</div>
      <el-button type="primary" size="small" :disabled="!canWrite" @click="openFilterRuleDialog(-1)">新增规则</el-button>
    </header>
    <el-table empty-text="暂无关键词规则" :data="filterRules.rules" v-loading="filterRules.loading">
      <el-table-column prop="name" label="名称" />
      <el-table-column label="操作" width="120" align="right">
        <template #default="{ $index }">
          <el-button link type="primary" :disabled="!canWrite" @click="openFilterRuleDialog($index)">编辑</el-button>
          <el-button link type="danger" :disabled="!canWrite" @click="deleteFilterRule($index)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </section>

  <el-dialog v-model="filterRules.dialogVisible" :title="filterRules.editIndex >= 0 ? '编辑过滤词规则' : '新增过滤词规则'" width="480px" append-to-body>
    <el-form label-position="top">
      <el-form-item label="名称">
        <el-input v-model="filterRules.form.name" placeholder="如：综艺、动漫" />
      </el-form-item>
      <el-form-item label="过滤词">
        <el-input v-model="filterRules.form.keywords" placeholder="用 | 分隔，如：纯享版|会员版|花絮" />
        <div class="manage-note">文件名包含任意过滤词的文件不会被转存</div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="filterRules.dialogVisible = false">取消</el-button>
      <el-button type="primary" :disabled="!canWrite" @click="saveFilterRule">保存</el-button>
    </template>
  </el-dialog>
</template>
