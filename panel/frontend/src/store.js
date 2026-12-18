import { defineStore } from 'pinia'
import { api } from './api'

export const useAuthStore = defineStore('auth', {
  state: () => ({ user: null, loaded: false, loading: false, loadError: '' }),
  getters: {
    can: (s) => (permission) => !!s.user?.permissions?.includes(permission),
    roleName() { return this.user?.role_name || this.user?.role || '' },
  },
  actions: {
    async fetchMe() {
      this.loaded = false
      this.loading = true
      this.loadError = ''
      try {
        const { user } = await api('/auth/me', { timeout: 10000 })
        this.user = user
      } catch (error) {
        this.user = null
        if (error.status !== 401) this.loadError = error.message
      } finally {
        this.loaded = true
        this.loading = false
      }
    },
    async login(username, password) {
      const { user } = await api('/auth/login', { method: 'POST', body: { username, password } })
      this.user = user
      this.loaded = true
    },
    async logout() {
      try { await api('/auth/logout', { method: 'POST' }) } catch { /* 忽略 */ }
      this.user = null
    },
  },
})
