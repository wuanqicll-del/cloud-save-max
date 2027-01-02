<script setup lang="ts">
import { useBackStep } from '@/router/mobileBack'

const menu = useTemplateRef<{ handleClose: () => void }>('menu')
const open = ref(false)
useBackStep(() => open.value, () => menu.value?.handleClose())
</script>

<template>
  <el-dropdown ref="menu" trigger="click" @visible-change="open = $event">
    <slot />
    <template #dropdown><slot name="dropdown" /></template>
  </el-dropdown>
</template>
