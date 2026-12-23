<template>
  <div class="app-shell">
    <div v-if="routeLoading" class="route-progress" role="progressbar" aria-label="正在载入页面"><span /></div>
    <header class="topbar">
      <router-link to="/dashboard" class="brand" @pointerenter="prefetchRoute('/dashboard')" @focus="prefetchRoute('/dashboard')">
        <img src="/assets/dstui/icon_campfire.png?v=4" alt="" />
        <span class="brand-copy">
          <strong>饥荒联机版</strong>
          <small>DON'T STARVE TOGETHER · 服务器管理</small>
        </span>
      </router-link>

      <div class="topbar-actions">
        <div v-if="saveStore.loaded && scope !== 'working'" class="save-picker">
          <div v-if="scope === 'active'" class="active-save-context">
            <span>当前开服</span><strong>{{ saveStore.activeName }}</strong>
          </div>
          <span v-else-if="scope !== 'working'" class="panel-scope">后台管理</span>
        </div>

        <el-dropdown @command="onCommand" trigger="click">
          <button class="user-chip">
            <span class="user-seal">{{ auth.user?.username?.slice(0, 1).toUpperCase() }}</span>
            <span class="user-copy">
              <strong>{{ auth.user?.username }}</strong>
              <small>{{ auth.roleName }}</small>
            </span>
            <el-icon><ArrowDown /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="changePw">修改密码</el-dropdown-item>
              <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <div class="nav-band">
      <nav class="game-tabs" aria-label="管理页面" ref="tabsEl">
        <div v-for="group in menuGroups" :key="group.label" class="nav-group">
          <span class="nav-group-label">{{ group.label }}</span>
          <div class="nav-group-items">
            <router-link v-for="item in group.items" :key="item.path" :to="item.path"
                         class="game-tab" :class="{ active: isActive(item.path) }"
                         @pointerenter="prefetchRoute(item.path)" @focus="prefetchRoute(item.path)">
              <span>{{ item.title }}</span>
            </router-link>
          </div>
        </div>
      </nav>
    </div>

    <div v-if="restartStore.pending.length" class="pending-restart-bar" role="alert">
      <el-icon><Warning /></el-icon>
      <span>{{ pendingMessage }}</span>
      <router-link v-if="auth.can('saves.view')" to="/saves">查看存档</router-link>
      <router-link v-if="auth.can('dashboard.view')" to="/dashboard">前往总览</router-link>
    </div>

    <main class="main-area" ref="mainEl">
      <router-view v-slot="{ Component }">
        <transition name="page-fade" mode="out-in" @after-enter="resetScroll">
          <component :is="Component" :key="$route.path" />
        </transition>
      </router-view>
    </main>
  </div>

  <el-dialog v-model="pwDialog" title="修改密码" width="420px" :close-on-click-modal="false">
    <el-form label-position="top">
      <el-form-item label="原密码"><el-input v-model="pwForm.old" type="password" show-password /></el-form-item>
      <el-form-item label="新密码"><el-input v-model="pwForm.n1" type="password" show-password placeholder="至少 8 位" /></el-form-item>
      <el-form-item label="确认新密码"><el-input v-model="pwForm.n2" type="password" show-password /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="pwDialog = false">取消</el-button>
      <el-button type="primary" :loading="pwLoading" @click="changePassword">确认修改</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDown, Warning } from '@element-plus/icons-vue'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'
import { useServerStore } from '../serverStore'
import { useRestartStore } from '../restartStore'
import { api } from '../api'
import { prefetchRoute } from '../router'

const auth = useAuthStore()
const saveStore = useSaveStore()
const serverStore = useServerStore()
const restartStore = useRestartStore()
const router = useRouter()
const pwDialog = ref(false)
const pwLoading = ref(false)
const tabsEl = ref(null)
const mainEl = ref(null)
const routeLoading = ref(false)
const pwForm = reactive({ old: '', n1: '', n2: '' })

const scope = computed(() => router.currentRoute.value.meta.scope || 'active')
const pendingMessage = computed(() => {
  const rows = restartStore.pending.map(row => ({
    ...row,
    name: saveStore.clusters.find(cluster => cluster.dir === row.cluster)?.name || row.cluster,
    active: row.cluster === saveStore.activeDir,
  }))
  if (!rows.length) return ''
  if (rows.length > 1) return `有 ${rows.length} 个存档存在待生效修改：${rows.map(row => row.name).join('、')}`
  const row = rows[0]
  const reasons = row.reasons.length ? `（${row.reasons.join('、')}）` : ''
  if (row.active && serverStore.job?.status === 'running') return `当前开服存档「${row.name}」正在重启，修改将在就绪后生效`
  return row.active
    ? `当前开服存档「${row.name}」有待生效修改${reasons}，完整启动或重启后生效`
    : `配置存档「${row.name}」有待生效修改${reasons}，将在该存档下次启动时生效`
})
let routeProgressTimer = null
let pendingTimer = null

function finishRouteLoading() {
  clearTimeout(routeProgressTimer)
  routeProgressTimer = null
  routeLoading.value = false
}

const removeBefore = router.beforeEach((to, from) => {
  if (to.path === from.path) return
  clearTimeout(routeProgressTimer)
  routeProgressTimer = setTimeout(() => { routeLoading.value = true }, 160)
})
const removeAfter = router.afterEach(finishRouteLoading)
const removeError = router.onError(finishRouteLoading)

function resetScroll() {
  mainEl.value?.scrollTo({ top: 0 })
}

onBeforeUnmount(() => {
  removeBefore()
  removeAfter()
  removeError()
  finishRouteLoading()
  clearInterval(pendingTimer)
  window.removeEventListener('focus', refreshPending)
  serverStore.stopPolling()
})

const menuGroups = computed(() => [
  {
    label: '当前开服',
    items: [
      ...(auth.can('dashboard.view') ? [{ path: '/dashboard', title: '总览' }] : []),
      ...(auth.can('console.execute') ? [{ path: '/console', title: '控制台' }] : []),
      ...(auth.can('players.view') ? [{ path: '/players', title: '玩家' }] : []),
    ],
  },
  {
    label: '配置存档',
    items: [
      ...(auth.can('world.view') ? [{ path: '/world', title: '世界设置' }] : []),
      ...(auth.can('mods.view') ? [{ path: '/mods', title: '模组' }] : []),
      ...(auth.can('settings.view') ? [{ path: '/settings', title: '服务器' }] : []),
    ],
  },
  {
    label: '后台管理',
    items: [
      ...(auth.can('saves.view') ? [{ path: '/saves', title: '存档' }, { path: '/migration', title: '配置迁移' }] : []),
      ...(auth.can('users.manage') ? [{ path: '/users', title: '用户' }, { path: '/audit', title: '记录' }] : []),
      ...(auth.can('server.update') || auth.can('settings.edit') || auth.can('server.control') ? [{ path: '/panel-settings', title: '设置' }] : []),
    ],
  },
].filter(group => group.items.length))

function isActive(path) {
  return router.currentRoute.value.path === path
}

async function scrollActiveTab() {
  await nextTick()
  const nav = tabsEl.value
  const active = nav?.querySelector('.game-tab.active')
  if (!nav || !active || nav.scrollWidth <= nav.clientWidth) return
  const navRect = nav.getBoundingClientRect()
  const activeRect = active.getBoundingClientRect()
  nav.scrollTo({
    left: nav.scrollLeft + activeRect.left - navRect.left - (nav.clientWidth - activeRect.width) / 2,
    behavior: 'smooth',
  })
}

function refreshPending() {
  restartStore.refresh().catch(() => {})
}

onMounted(() => {
  saveStore.refresh().catch(() => {})
  refreshPending()
  pendingTimer = setInterval(() => { if (!document.hidden) refreshPending() }, 30000)
  window.addEventListener('focus', refreshPending)
  if (auth.can('dashboard.view')) serverStore.refresh()
  scrollActiveTab()
})
watch(() => router.currentRoute.value.path, scrollActiveTab)

function onCommand(command) {
  if (command === 'logout') {
    auth.logout().then(() => router.push('/login'))
  } else if (command === 'changePw') {
    pwForm.old = pwForm.n1 = pwForm.n2 = ''
    pwDialog.value = true
  }
}

async function changePassword() {
  if (pwForm.n1.length < 8) return ElMessage.warning('新密码至少 8 位')
  if (pwForm.n1 !== pwForm.n2) return ElMessage.warning('两次输入的新密码不一致')
  pwLoading.value = true
  try {
    await api('/auth/change_password', { method: 'POST', body: { old_password: pwForm.old, new_password: pwForm.n1 } })
    ElMessage.success('密码已修改')
    pwDialog.value = false
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    pwLoading.value = false
  }
}
</script>
