<script setup lang="ts">
import { useBackStep } from '@/router/mobileBack'

defineProps<{ placeholder?: string }>()
const value = defineModel<string | null>()
const picker = useTemplateRef<{ handleClose: () => void }>('picker')
const open = ref(false)
useBackStep(() => open.value, () => picker.value?.handleClose())
</script>

<template>
  <el-date-picker ref="picker" v-model="value" type="date" value-format="YYYY-MM-DD"
    :placeholder="placeholder || '选择起始日期'" style="width: 100%" clearable :editable="false" @visible-change="open = $event" />
</template>
