import { defineStore } from 'pinia'
import { api } from './api'

let refreshPromise = null

export const useRestartStore = defineStore('restart', {
  state: () => ({ pending: [], loaded: false }),
  getters: {
    forCluster: (s) => cluster => s.pending.find(row => row.cluster === cluster) || null,
  },
  actions: {
    async refresh() {
      if (refreshPromise) return refreshPromise
      const request = (async () => {
        const data = await api('/cluster/restart-pending')
        this.pending = data.pending
        this.loaded = true
      })()
      refreshPromise = request
      try {
        return await request
      } finally {
        if (refreshPromise === request) refreshPromise = null
      }
    },
  },
})
