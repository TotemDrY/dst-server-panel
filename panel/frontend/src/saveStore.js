import { defineStore } from 'pinia'
import { api } from './api'

let refreshPromise = null

/**
 * 存档上下文（全局共享）：
 * - 开服存档(active)：面板启动/停止的集群，仪表盘/控制台/玩家管理作用于它
 * - 工作存档(working)：顶栏选中的存档，世界设置/Mod/存档管理/服务器设置
 *   等所有「绑定存档」的页面统一编辑它，跨页面保持，刷新不丢（localStorage）
 */
export const useSaveStore = defineStore('save', {
  state: () => ({
    clusters: [],
    working: localStorage.getItem('dst_working_save') || '',
    loaded: false,
  }),
  getters: {
    activeCluster: (s) => s.clusters.find(c => c.active) || null,
    activeName() { return this.activeCluster?.name || '' },
    activeDir() { return this.activeCluster?.dir || '' },
    workingCluster: (s) => s.clusters.find(c => c.dir === s.working) || null,
    workingName() { return this.workingCluster?.name || this.working },
    isWorkingActive() { return !!this.workingCluster?.active },
  },
  actions: {
    async refresh() {
      if (refreshPromise) return refreshPromise
      const request = (async () => {
        const data = await api('/cluster/local')
        this.clusters = data.clusters
        if (!this.working || !this.clusters.find(c => c.dir === this.working)) {
          this.working = data.active || this.clusters[0]?.dir || ''
          localStorage.setItem('dst_working_save', this.working)
        }
        this.loaded = true
      })()
      refreshPromise = request
      try {
        return await request
      } finally {
        if (refreshPromise === request) refreshPromise = null
      }
    },
    setWorking(dir) {
      this.working = dir
      localStorage.setItem('dst_working_save', dir)
    },
    async activate(dir) {
      await api('/cluster/activate', { method: 'POST', body: { dir } })
      await this.refresh()
    },
  },
})
