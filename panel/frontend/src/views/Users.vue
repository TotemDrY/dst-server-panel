<template>
  <div class="page users-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">PANEL ACCOUNTS</div>
        <h1 class="page-title">用户与权限</h1>
        <div class="page-desc">最多 5 个分组；服务器唯一，其他分组独立配置权限。</div>
      </div>
      <div class="page-actions">
        <el-button :disabled="groups.length >= maxGroups" @click="openGroupEditor()">新建分组</el-button>
        <el-button type="primary" @click="openCreateUser">新建用户</el-button>
      </div>
    </div>

    <section class="groups-panel">
      <div class="section-heading"><h2>权限分组</h2><small>{{ groups.length }} / {{ maxGroups }} 个分组</small></div>
      <el-table :data="groups" v-loading="loading" class="mobile-cards groups-table">
        <el-table-column label="等级" width="80" class-name="group-level-column">
          <template #default="{ row }"><span class="group-level">{{ row.level }} 级</span></template>
        </el-table-column>
        <el-table-column label="分组" min-width="180" class-name="group-name-column">
          <template #default="{ row }">
            <div class="group-name"><strong>{{ row.name }}</strong><el-tag v-if="row.is_system" type="danger" size="small">最高权限</el-tag></div>
          </template>
        </el-table-column>
        <el-table-column label="权限" min-width="180" class-name="group-permissions-column">
          <template #default="{ row }"><span>{{ row.is_system ? '全部权限（固定）' : `${row.permissions.length} 项权限` }}</span></template>
        </el-table-column>
        <el-table-column label="成员" width="90" align="center" class-name="group-count-column">
          <template #default="{ row }">{{ row.user_count }} 人</template>
        </el-table-column>
        <el-table-column label="操作" width="210" align="right" class-name="group-actions-column">
          <template #default="{ row }">
            <el-button size="small" text :disabled="row.is_system && auth.user?.role !== 'admin'" @click="openGroupEditor(row)">
              {{ row.is_system ? '重命名' : '编辑权限' }}
            </el-button>
            <el-button size="small" text type="danger" :disabled="row.is_system || row.user_count > 0" @click="removeGroup(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section class="users-panel">
      <div class="section-heading"><h2>面板用户</h2><small>{{ users.length }} 个账户</small></div>
      <el-table :data="users" v-loading="loading" class="mobile-cards users-table">
        <el-table-column label="用户" min-width="180" class-name="user-name-column">
          <template #default="{ row }">
            <div class="account-name"><span>{{ row.username.slice(0, 1).toUpperCase() }}</span><strong>{{ row.username }}</strong></div>
          </template>
        </el-table-column>
        <el-table-column label="分组" width="150" class-name="user-role-column">
          <template #default="{ row }"><el-tag :type="row.role === 'admin' ? 'danger' : 'info'">{{ row.role_name }}</el-tag></template>
        </el-table-column>
        <el-table-column label="创建时间" width="190" class-name="user-created-column">
          <template #default="{ row }"><span class="created-at">{{ new Date(row.created_at * 1000).toLocaleString('zh-CN') }}</span></template>
        </el-table-column>
        <el-table-column label="操作" width="320" align="right" class-name="user-actions-column">
          <template #default="{ row }">
            <el-button v-if="row.role === 'admin' && auth.user?.role === 'admin'" size="small" text type="warning" @click="openTransfer(row)">转让服务器</el-button>
            <template v-if="row.role !== 'admin'">
              <el-button size="small" text @click="openEdit(row)">编辑分组</el-button>
              <el-button size="small" text type="warning" @click="resetPw(row)">重置密码</el-button>
              <el-button size="small" text type="danger" :disabled="row.id === auth.user?.id" @click="removeUser(row)">删除</el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <el-dialog v-model="createDialog" title="新建用户" width="430px">
      <el-form label-position="top">
        <el-form-item label="用户名" :error="usernameError"><el-input v-model="createForm.username" maxlength="32" placeholder="2–32 位英文字母、数字、下划线或连字符" /></el-form-item>
        <el-form-item label="初始密码"><el-input v-model="createForm.password" type="password" placeholder="至少 8 位，首次登录需修改" show-password /></el-form-item>
        <el-form-item label="分组">
          <el-select v-model="createForm.group_id" style="width: 100%"><el-option v-for="group in nonOwnerGroups" :key="group.id" :label="group.name" :value="group.id" /></el-select>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="createDialog = false">取消</el-button><el-button type="primary" :loading="acting" @click="createUser">创建用户</el-button></template>
    </el-dialog>

    <el-dialog v-model="editDialog" :title="`编辑用户：${activeUser?.username}`" width="430px">
      <el-form label-position="top">
        <el-form-item label="分组">
          <el-select v-model="editGroupId" style="width: 100%"><el-option v-for="group in nonOwnerGroups" :key="group.id" :label="group.name" :value="group.id" /></el-select>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="editDialog = false">取消</el-button><el-button type="primary" :loading="acting" @click="saveEdit">保存分组</el-button></template>
    </el-dialog>

    <el-dialog v-model="groupDialog" :title="groupForm.id ? (groupForm.is_system ? '重命名服务器分组' : '编辑分组权限') : '新建分组'" width="680px" :close-on-click-modal="false">
      <el-form label-position="top">
        <el-form-item label="分组名称"><el-input v-model="groupForm.name" maxlength="20" show-word-limit placeholder="例如：值班管理、活动成员" /></el-form-item>
      </el-form>
      <el-alert v-if="groupForm.is_system" type="info" :closable="false" title="服务器固定拥有全部权限，只能修改分组名称。" />
      <div v-else class="permission-editor">
        <el-alert v-if="missing.length" type="warning" :closable="false" :title="'所选操作还需要勾选 ' + missing.join('、')" />
        <div v-for="category in permissionGroups" :key="category.name" class="permission-category">
          <h3>{{ category.name }}</h3>
          <el-checkbox-group v-model="groupForm.permissions">
            <el-checkbox v-for="permission in category.items" :key="permission.key" :value="permission.key">
              {{ permission.label }}
            </el-checkbox>
          </el-checkbox-group>
        </div>
      </div>
      <template #footer>
        <el-button @click="groupDialog = false">取消</el-button>
        <el-button type="primary" :loading="acting" @click="saveGroup">保存分组</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="transferDialog" title="转让服务器身份" width="500px" :close-on-click-modal="false">
      <el-alert type="warning" :closable="false" class="transfer-alert"
                title="转让后，目标用户将成为唯一服务器，你将进入所选分组。双方的新权限会立即生效。" />
      <el-form label-position="top">
        <el-form-item label="新服务器">
          <el-select v-model="transferForm.target_user_id" style="width: 100%" placeholder="选择其他用户">
            <el-option v-for="user in transferTargets" :key="user.id" :label="`${user.username}（${user.role_name}）`" :value="user.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="我转让后的分组">
          <el-select v-model="transferForm.owner_group_id" style="width: 100%">
            <el-option v-for="group in nonOwnerGroups" :key="group.id" :label="group.name" :value="group.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="transferDialog = false">取消</el-button><el-button type="danger" :loading="acting" @click="transferOwner">确认转让</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useAuthStore } from '../store'

const auth = useAuthStore()
const users = ref([])
const groups = ref([])
const permissionCatalog = ref([])
const maxGroups = ref(5)
const loading = ref(false)
const acting = ref(false)
const createDialog = ref(false)
const editDialog = ref(false)
const groupDialog = ref(false)
const transferDialog = ref(false)
const activeUser = ref(null)
const editGroupId = ref(null)
const createForm = reactive({ username: '', password: '', group_id: null })
const groupForm = reactive({ id: null, name: '', permissions: [], is_system: false })
const transferForm = reactive({ target_user_id: null, owner_group_id: null })

const nonOwnerGroups = computed(() => groups.value.filter(group => group.role !== 'admin'))
const transferTargets = computed(() => users.value.filter(user => user.role !== 'admin'))
const permissionGroups = computed(() => {
  const categories = []
  for (const permission of permissionCatalog.value) {
    let category = categories.find(row => row.name === permission.category)
    if (!category) {
      category = { name: permission.category, items: [] }
      categories.push(category)
    }
    category.items.push(permission)
  }
  return categories
})

async function load() {
  loading.value = true
  try {
    const [userData, groupData] = await Promise.all([api('/users'), api('/users/groups')])
    users.value = userData.users
    groups.value = groupData.groups
    permissionCatalog.value = groupData.permission_catalog
    maxGroups.value = groupData.max_groups
    if (!nonOwnerGroups.value.some(group => group.id === createForm.group_id)) {
      createForm.group_id = nonOwnerGroups.value.find(group => group.role === 'viewer')?.id || nonOwnerGroups.value[0]?.id || null
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function openCreateUser() {
  createForm.username = createForm.password = ''
  createDialog.value = true
}

const usernameError = computed(() => createForm.username && !/^[a-zA-Z0-9_-]{2,32}$/.test(createForm.username)
  ? '请输入 2–32 位英文字母、数字、下划线或连字符' : '')

async function createUser() {
  if (usernameError.value) return
  if (!createForm.username || createForm.password.length < 8 || !createForm.group_id) return ElMessage.warning('请填写用户名、至少 8 位密码并选择分组')
  acting.value = true
  try {
    await api('/users', { method: 'POST', body: { ...createForm } })
    ElMessage.success('用户已创建，首次登录需修改密码')
    createDialog.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    acting.value = false
  }
}

function openEdit(row) {
  activeUser.value = row
  editGroupId.value = row.group_id
  editDialog.value = true
}

async function saveEdit() {
  acting.value = true
  try {
    await api(`/users/${activeUser.value.id}`, { method: 'PATCH', body: { group_id: editGroupId.value } })
    ElMessage.success('用户分组已保存')
    editDialog.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    acting.value = false
  }
}

const required = {
  'server.control': ['dashboard.view'],
  'server.update': ['settings.view'],
  'players.manage': ['players.view'],
  'world.edit': ['world.view'],
  'mods.edit': ['mods.view'],
  'settings.edit': ['settings.view'],
  'saves.download_full': ['saves.view', 'saves.download'],
  'saves.download': ['saves.view'],
  'saves.backup': ['saves.view'],
  'saves.activate': ['saves.view'],
  'saves.manage': ['saves.view'],
}
const missing = computed(() => {
  const selected = groupForm.permissions
  const keys = new Set(selected.flatMap(key => required[key] || []))
  return permissionCatalog.value.filter(p => keys.has(p.key) && !selected.includes(p.key)).map(p => p.label)
})

function openGroupEditor(row = null) {
  groupForm.id = row?.id || null
  groupForm.name = row?.name || ''
  groupForm.permissions = [...(row?.permissions || ['dashboard.view'])]
  groupForm.is_system = !!row?.is_system
  groupDialog.value = true
}

async function saveGroup() {
  if (!groupForm.is_system && missing.value.length) return ElMessage.warning('请先勾选 ' + missing.value.join('、'))
  if (!groupForm.name.trim()) return ElMessage.warning('请输入分组名称')
  if (!groupForm.is_system && !groupForm.permissions.length) return ElMessage.warning('每个分组至少需要一项权限')
  acting.value = true
  try {
    const body = { name: groupForm.name.trim(), ...(groupForm.is_system ? {} : { permissions: groupForm.permissions }) }
    await api(groupForm.id ? `/users/groups/${groupForm.id}` : '/users/groups', { method: groupForm.id ? 'PATCH' : 'POST', body })
    ElMessage.success('分组已保存')
    groupDialog.value = false
    await Promise.all([load(), auth.fetchMe()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    acting.value = false
  }
}

function removeGroup(row) {
  ElMessageBox.confirm(`确定删除分组「${row.name}」？`, '删除分组', {
    type: 'error', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger',
  }).then(async () => {
    try {
      await api(`/users/groups/${row.id}`, { method: 'DELETE' })
      ElMessage.success('分组已删除')
      await load()
    } catch (e) { ElMessage.error(e.message) }
  }).catch(() => {})
}

function resetPw(row) {
  ElMessageBox.prompt(`为用户 ${row.username} 设置新密码（至少 8 位，其所有会话将失效）`, '重置密码',
    { inputType: 'password', confirmButtonText: '重置', cancelButtonText: '取消' })
    .then(async ({ value }) => {
      if (!value || value.length < 8) return ElMessage.warning('密码至少 8 位')
      try {
        await api(`/users/${row.id}`, { method: 'PATCH', body: { password: value } })
        ElMessage.success('密码已重置，该用户下次登录需修改密码')
      } catch (e) { ElMessage.error(e.message) }
    }).catch(() => {})
}

function removeUser(row) {
  ElMessageBox.confirm(`确定删除用户 ${row.username}？`, '删除用户', {
    type: 'error', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger',
  }).then(async () => {
    try {
      await api(`/users/${row.id}`, { method: 'DELETE' })
      ElMessage.success('用户已删除')
      await load()
    } catch (e) { ElMessage.error(e.message) }
  }).catch(() => {})
}

function openTransfer() {
  transferForm.target_user_id = null
  transferForm.owner_group_id = nonOwnerGroups.value.find(group => group.role === 'operator')?.id || nonOwnerGroups.value[0]?.id || null
  transferDialog.value = true
}

async function transferOwner() {
  const target = users.value.find(user => user.id === transferForm.target_user_id)
  if (!target || !transferForm.owner_group_id) return ElMessage.warning('请选择新服务器和转让后的分组')
  try {
    await ElMessageBox.confirm(`确定将唯一服务器身份转让给「${target.username}」？`, '服务器转让确认', {
      type: 'warning', confirmButtonText: '确认转让', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger',
    })
  } catch { return }
  acting.value = true
  try {
    await api('/users/transfer-owner', { method: 'POST', body: { ...transferForm } })
    ElMessage.success('服务器身份已转让')
    transferDialog.value = false
    await Promise.all([load(), auth.fetchMe()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    acting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.groups-panel, .users-panel { padding: 20px; background: rgba(29, 20, 12, .35); border: 1px solid var(--line-soft); }
.users-panel { margin-top: 20px; }
.group-level { color: var(--gold); font: 13px ui-monospace, monospace; }
.group-name { display: flex; align-items: center; gap: 8px; }
.group-name strong { color: var(--cream); font-weight: 500; }
.account-name { display: flex; align-items: center; gap: 11px; }
.account-name > span { width: 33px; height: 33px; display: grid; place-items: center; color: var(--gold); background: #2a1e12; border: 1px solid var(--line); border-radius: 50%; }
.account-name strong { min-width: 0; color: var(--cream); font-weight: 500; overflow-wrap: anywhere; }
.permission-editor { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 24px; }
.permission-category { padding: 12px 14px; background: rgba(24, 17, 10, .45); border: 1px solid var(--line-soft); }
.permission-category h3 { margin: 0 0 8px; color: var(--gold); font-size: 14px; font-weight: 500; }
.permission-category .el-checkbox { display: flex; margin-right: 0; white-space: normal; }
.transfer-alert { margin-bottom: 16px; }
@media (max-width: 760px) {
  .groups-panel, .users-panel { padding: 12px 8px; }
  .permission-editor { grid-template-columns: 1fr; }
  .users-table :deep(.el-table__row), .groups-table :deep(.el-table__row) { grid-template-columns: minmax(0, 1fr) auto; border-bottom: 1px solid var(--line-soft); }
  .users-table :deep(.el-table__row:last-child), .groups-table :deep(.el-table__row:last-child) { border-bottom: 0; }
  .users-table :deep(.user-name-column), .groups-table :deep(.group-name-column) { grid-column: 1; }
  .users-table :deep(.user-role-column), .groups-table :deep(.group-level-column) { grid-column: 2; align-self: center; }
  .users-table :deep(.user-created-column), .users-table :deep(.user-actions-column),
  .groups-table :deep(.group-permissions-column), .groups-table :deep(.group-count-column), .groups-table :deep(.group-actions-column) { grid-column: 1 / -1; }
  .users-table :deep(.user-created-column), .groups-table :deep(.group-permissions-column), .groups-table :deep(.group-count-column) { color: var(--muted); font-size: 12px; }
  .users-table :deep(.user-actions-column .cell), .groups-table :deep(.group-actions-column .cell) { display: flex; gap: 5px; flex-wrap: wrap; }
  .users-table :deep(.user-actions-column .el-button), .groups-table :deep(.group-actions-column .el-button) { margin: 0; }
}
</style>
