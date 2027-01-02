<script setup lang="ts">
import PageHeading from '@/components/PageHeading.vue'
import ActionMenu from '@/components/ActionMenu.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import '@/styles/management.css'
import { ElMessage } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'

import RoleAssignDialog from '@/features/users/RoleAssignDialog.vue'
import { USER_WRITE } from '@/constants/permissions'
import {
  batchSetUserRoles,
  batchSetUserStatus,
  createUser,
  fetchRoles,
  fetchUsers,
  setUserRoles,
  setUserStatus,
} from '@/features/users/api'
import { useAuthStore } from '@/stores/auth'
import type { RoleItem, UserItem } from '@/features/users/api'

const auth = useAuthStore()
const isMobile = useIsMobile()
const canWrite = computed(() => auth.permissions.includes(USER_WRITE))

const loading = ref(false)
const users = ref<UserItem[]>([])
const total = ref(0)
const selectedRows = ref<UserItem[]>([])
const roles = ref<RoleItem[]>([])
const roleDialogVisible = ref(false)
const roleDialogTitle = ref('分配角色')
const currentRoleUserId = ref<number | null>(null)
const currentRoleIds = ref<number[]>([])

const query = reactive({
  page: 1,
  page_size: 10,
  q: '',
})

const createDialogVisible = ref(false)
const createForm = reactive({
  username: '',
  email: '',
  password: '',
})

async function loadRoles() {
  const data = await fetchRoles()
  roles.value = data.map((item) => ({
    id: item.id,
    name: item.name,
    description: item.description,
  }))
}

async function loadUsers() {
  loading.value = true
  try {
    const data = await fetchUsers({ ...query, q: query.q || undefined })
    users.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

function handleSelectionChange(rows: UserItem[]) {
  selectedRows.value = rows
}

async function toggleStatus(row: UserItem, isActive: boolean) {
  await setUserStatus(row.id, isActive)
  ElMessage.success('状态已更新')
  await loadUsers()
}

function openRoleDialog(row?: UserItem) {
  currentRoleUserId.value = row?.id || null
  currentRoleIds.value = row?.roles.map((item) => item.id) || []
  roleDialogTitle.value = row ? `为 ${row.username} 分配角色` : '批量分配角色'
  roleDialogVisible.value = true
}

async function submitRoleDialog(roleIds: number[]) {
  if (currentRoleUserId.value) {
    await setUserRoles(currentRoleUserId.value, roleIds)
  } else {
    await batchSetUserRoles(
      selectedRows.value.map((item) => item.id),
      roleIds,
    )
  }
  roleDialogVisible.value = false
  ElMessage.success('角色分配成功')
  await loadUsers()
}

async function handleBatchStatus(isActive: boolean) {
  await batchSetUserStatus(
    selectedRows.value.map((item) => item.id),
    isActive,
  )
  ElMessage.success('批量状态已更新')
  await loadUsers()
}

async function handleCreateUser() {
  await createUser(createForm)
  createDialogVisible.value = false
  createForm.username = ''
  createForm.email = ''
  createForm.password = ''
  ElMessage.success('用户创建成功')
  await loadUsers()
}

onMounted(async () => {
  await Promise.all([loadRoles(), loadUsers()])
})
</script>

<template>
  <div class="shell-page">
    <PageHeading title="用户管理" :count="total">
      <template #actions>
        <el-button v-if="canWrite" type="primary" aria-label="新建用户" @click="createDialogVisible = true">
          <CloudIcon name="plus" :size="18" /><span class="action-label">新建用户</span>
        </el-button>
      </template>
    </PageHeading>

    <section class="glass-panel manage-panel">
      <div class="manage-bar">
        <div class="user-search manage-actions">
          <el-input v-model="query.q" placeholder="搜索用户名或邮箱" clearable @keyup.enter="loadUsers" @clear="loadUsers">
            <template #prefix><CloudIcon name="search" :size="17" /></template>
          </el-input>
          <el-button :loading="loading" @click="loadUsers">搜索</el-button>
        </div>
        <div v-if="canWrite && selectedRows.length" class="manage-actions">
          <span class="manage-subtitle">已选 {{ selectedRows.length }} 人</span>
          <el-button link type="primary" @click="handleBatchStatus(true)">批量启用</el-button>
          <el-button link type="danger" @click="handleBatchStatus(false)">批量禁用</el-button>
          <el-button link type="primary" @click="openRoleDialog()">批量分配角色</el-button>
        </div>
      </div>
      <el-table :data="users" v-loading="loading" @selection-change="handleSelectionChange" empty-text="暂无用户">
        <el-table-column v-if="canWrite" type="selection" :width="isMobile ? 40 : 48" />
        <el-table-column label="用户" :min-width="isMobile ? 136 : 220">
          <template #default="{ row }">
            <div class="user-id">
              <span v-if="!isMobile" class="user-avatar">{{ row.username?.slice(0, 1).toUpperCase() }}</span>
              <div>
                <strong class="manage-name">{{ row.username }}</strong>
                <div class="manage-subtitle">{{ row.email }}</div>
                <div v-if="isMobile && row.roles.length" class="manage-state">
                  <el-tag v-for="role in row.roles" :key="role.id" size="small" type="info">{{ role.name }}</el-tag>
                </div>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column v-if="!isMobile" label="角色" min-width="150">
          <template #default="{ row }">
            <div class="manage-state">
              <el-tag v-for="role in row.roles" :key="role.id" type="info">{{ role.name }}</el-tag>
              <span v-if="!row.roles.length" class="manage-subtitle">未分配</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column :label="isMobile && canWrite ? '状态与操作' : '状态'" :width="isMobile ? 104 : 94" align="right">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'danger'">{{ row.is_active ? '启用' : '禁用' }}</el-tag>
            <ActionMenu v-if="canWrite && isMobile">
              <button type="button" class="icon-button" :aria-label="`管理 ${row.username}`"><CloudIcon name="more" :size="19" /></button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item @click="openRoleDialog(row)">分配角色</el-dropdown-item>
                  <el-dropdown-item @click="toggleStatus(row, !row.is_active)">{{ row.is_active ? '禁用' : '启用' }}</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </ActionMenu>
          </template>
        </el-table-column>
        <el-table-column v-if="canWrite && !isMobile" label="操作" width="160" align="right" fixed="right">
          <template #default="{ row }">
            <el-button link :type="row.is_active ? 'danger' : 'primary'" @click="toggleStatus(row, !row.is_active)">
              {{ row.is_active ? '禁用' : '启用' }}
            </el-button>
            <el-button link type="primary" @click="openRoleDialog(row)">分配角色</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="manage-pager">
        <el-pagination
          v-model:current-page="query.page"
          v-model:page-size="query.page_size"
          :size="isMobile ? 'small' : 'default'"
          :pager-count="isMobile ? 5 : 7"
          :layout="isMobile ? 'sizes, prev, pager, next' : 'total, sizes, prev, pager, next'"
          :total="total"
          @change="loadUsers"
        />
      </div>
    </section>

    <RoleAssignDialog
      v-model="roleDialogVisible"
      :roles="roles"
      :selected-role-ids="currentRoleIds"
      :title="roleDialogTitle"
      @submit="submitRoleDialog"
    />

    <el-dialog v-model="createDialogVisible" title="创建用户" width="420px">
      <el-form label-position="top">
        <el-form-item label="用户名">
          <el-input v-model="createForm.username" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="createForm.email" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="createForm.password" type="password" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleCreateUser">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.user-search {
  flex: 1 1 280px;
  max-width: 408px;
  flex-wrap: nowrap;
}
.user-id {
  display: flex;
  gap: 12px;
  align-items: center;
}
.user-id > div {
  min-width: 0;
}
.user-id :deep(.el-tag) {
  max-width: 100%;
  white-space: normal;
  height: auto;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.user-avatar {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  flex: none;
  border-radius: 50%;
  font-weight: 700;
  background: var(--tint);
  color: var(--accent);
}
.user-id .manage-state {
  gap: 4px;
  margin-top: 5px;
}
@media (max-width: 767px) {
  .user-search {
    max-width: 100%;
  }
  .manage-panel :deep(.cell) {
    padding-inline: 4px;
  }
  .manage-panel :deep(.el-dropdown) {
    vertical-align: middle;
  }
}
</style>
