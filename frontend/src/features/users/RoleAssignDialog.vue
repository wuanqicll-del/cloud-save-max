<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { RoleItem } from '@/features/users/api'

const props = defineProps<{
  modelValue: boolean
  roles: RoleItem[]
  selectedRoleIds: number[]
  title?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  submit: [value: number[]]
}>()

const innerVisible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const checkedRoleIds = ref<number[]>([])

watch(
  () => props.selectedRoleIds,
  (value) => {
    checkedRoleIds.value = [...value]
  },
  { immediate: true },
)

function handleSubmit() {
  emit('submit', checkedRoleIds.value)
}
</script>

<template>
  <el-dialog v-model="innerVisible" :title="title || '分配角色'" width="420px">
    <el-checkbox-group v-model="checkedRoleIds" class="role-choices">
      <el-checkbox v-for="role in roles" :key="role.id" :value="role.id">
        <span class="manage-name">{{ role.name }}</span>
        <span v-if="role.description" class="manage-subtitle">{{ role.description }}</span>
      </el-checkbox>
    </el-checkbox-group>
    <template #footer>
      <el-button @click="innerVisible = false">取消</el-button>
      <el-button type="primary" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.role-choices {
  display: grid;
}
.role-choices .el-checkbox {
  margin: 0;
  padding-block: 12px;
  height: auto;
  white-space: normal;
}
.role-choices .el-checkbox + .el-checkbox {
  border-top: 1px solid var(--panel-border);
}
</style>
