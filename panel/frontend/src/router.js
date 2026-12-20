import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from './store'

const routes = [
  { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true } },
  {
    path: '/',
    component: () => import('./components/Layout.vue'),
    children: [
      { path: '', redirect: '/dashboard' },
      { path: 'dashboard', component: () => import('./views/Dashboard.vue'), meta: { title: '运行状态', permission: 'dashboard.view', scope: 'active' } },
      { path: 'console', component: () => import('./views/Console.vue'), meta: { title: '控制台', permission: 'console.execute', scope: 'active' } },
      { path: 'players', component: () => import('./views/Players.vue'), meta: { title: '玩家管理', permission: 'players.view', scope: 'active' } },
      { path: 'world', component: () => import('./views/WorldSettings.vue'), meta: { title: '世界设置', permission: 'world.view', scope: 'working' } },
      { path: 'mods', component: () => import('./views/Mods.vue'), meta: { title: 'Mod 管理', permission: 'mods.view', scope: 'working' } },
      { path: 'saves', component: () => import('./views/Saves.vue'), meta: { title: '存档管理', permission: 'saves.view', scope: 'saves' } },
      { path: 'migration', component: () => import('./views/Migration.vue'), meta: { title: '配置迁移', permission: 'saves.view', scope: 'saves' } },
      { path: 'settings', component: () => import('./views/ClusterSettings.vue'), meta: { title: '服务器设置', permission: 'settings.view', scope: 'working' } },
      { path: 'users', component: () => import('./views/Users.vue'), meta: { title: '用户与分组', permission: 'users.manage', scope: 'panel' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({ history: createWebHistory(), routes })

function homeFor(auth) {
  const child = routes[1].children.find(route => route.path &&
    (!route.meta.permission || auth.can(route.meta.permission)))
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
  if (to.meta.permission && !auth.can(to.meta.permission)) return homeFor(auth)
  return true
})

export default router
