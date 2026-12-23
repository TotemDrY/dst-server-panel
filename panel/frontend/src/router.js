import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from './store'

function lazy(load) {
  let pending = null
  return () => {
    if (!pending) {
      pending = load().catch(error => {
        pending = null
        throw error
      })
    }
    return pending
  }
}

const loaders = {
  login: lazy(() => import('./views/Login.vue')),
  layout: lazy(() => import('./components/Layout.vue')),
  dashboard: lazy(() => import('./views/Dashboard.vue')),
  console: lazy(() => import('./views/Console.vue')),
  players: lazy(() => import('./views/Players.vue')),
  world: lazy(() => import('./views/WorldSettings.vue')),
  mods: lazy(() => import('./views/Mods.vue')),
  saves: lazy(() => import('./views/Saves.vue')),
  migration: lazy(() => import('./views/Migration.vue')),
  settings: lazy(() => import('./views/ClusterSettings.vue')),
  panelSettings: lazy(() => import('./views/PanelSettings.vue')),
  users: lazy(() => import('./views/Users.vue')),
  audit: lazy(() => import('./views/Audit.vue')),
}

const routes = [
  { path: '/login', component: loaders.login, meta: { public: true } },
  {
    path: '/',
    component: loaders.layout,
    children: [
      { path: '', redirect: '/dashboard' },
      { path: 'dashboard', component: loaders.dashboard, meta: { title: '运行状态', permission: 'dashboard.view', scope: 'active' } },
      { path: 'console', component: loaders.console, meta: { title: '控制台', permission: 'console.execute', scope: 'active' } },
      { path: 'players', component: loaders.players, meta: { title: '玩家管理', permission: 'players.view', scope: 'active' } },
      { path: 'world', component: loaders.world, meta: { title: '世界设置', permission: 'world.view', scope: 'working' } },
      { path: 'mods', component: loaders.mods, meta: { title: 'Mod 管理', permission: 'mods.view', scope: 'working' } },
      { path: 'saves', component: loaders.saves, meta: { title: '存档管理', permission: 'saves.view', scope: 'saves' } },
      { path: 'migration', component: loaders.migration, meta: { title: '配置迁移', permission: 'saves.view', scope: 'saves' } },
      { path: 'settings', component: loaders.settings, meta: { title: '服务器设置', permission: 'settings.view', scope: 'working' } },
      { path: 'panel-settings', component: loaders.panelSettings, meta: { title: '设置', permissions: ['server.update', 'settings.edit', 'server.control'], scope: 'panel' } },
      { path: 'users', component: loaders.users, meta: { title: '用户与分组', permission: 'users.manage', scope: 'panel' } },
      { path: 'audit', component: loaders.audit, meta: { title: '运维记录', permission: 'users.manage', scope: 'panel' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({ history: createWebHistory(), routes })

export function prefetchRoute(path) {
  for (const record of router.resolve(path).matched) {
    const component = record.components?.default
    if (typeof component === 'function') Promise.resolve(component()).catch(() => {})
  }
}

function canAccess(auth, meta) {
  if (meta.permission && !auth.can(meta.permission)) return false
  return !meta.permissions || meta.permissions.some(permission => auth.can(permission))
}

function homeFor(auth) {
  const child = routes[1].children.find(route => route.path && canAccess(auth, route.meta))
  return child ? `/${child.path}` : '/login'
}

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.fetchMe()
  if (to.meta.public) {
    if (auth.user && !auth.user.must_change_password && to.path === '/login') return homeFor(auth)
    return true
  }
  if (!auth.user) return '/login'
  if (auth.user.must_change_password && to.path !== '/login') return '/login?force_change=1'
  if (!canAccess(auth, to.meta)) return homeFor(auth)
  return true
})

export default router
