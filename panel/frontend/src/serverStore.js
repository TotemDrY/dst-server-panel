import { defineStore } from 'pinia'
import { ElMessage } from 'element-plus'
import { api } from './api'
import { useRestartStore } from './restartStore'

let pollTimer = null
let requestPending = false
let localUpdateVersion = 0

export const useServerStore = defineStore('server', {
  state: () => ({
    job: null,
    trackCompletion: false,
    completionMessage: '',
  }),
  actions: {
    track(job, completionMessage = '') {
      localUpdateVersion += 1
      this.job = job
      this.trackCompletion = true
      this.completionMessage = completionMessage
      this.startPolling()
    },
    setCompletionMessage(message) {
      this.completionMessage = message
      this.trackCompletion = true
      if (this.job?.status === 'running') this.startPolling()
    },
    async refresh() {
      if (requestPending) return
      requestPending = true
      const version = localUpdateVersion
      const previous = this.job
      const wasRunning = previous?.status === 'running'
      try {
        const job = await api('/server/operation')
        if (version !== localUpdateVersion) return
        if (job.status === 'running' && !wasRunning) this.trackCompletion = true
        this.job = job
        if (job.status === 'running') {
          this.startPolling()
          return
        }
        this.stopPolling()
        if (wasRunning && this.trackCompletion) {
          if (job.status === 'success') {
            ElMessage.success(this.completionMessage || job.message)
          } else if (job.status === 'failed') {
            const label = job.operation === 'start' ? '启动' : '重启'
            ElMessage.error(`${label}失败：${job.message}`)
          }
        }
        if (wasRunning && job.status === 'success') useRestartStore().refresh().catch(() => {})
        if (wasRunning) {
          this.trackCompletion = false
          this.completionMessage = ''
        }
      } catch {
        if (!wasRunning) this.stopPolling()
      } finally {
        requestPending = false
      }
    },
    startPolling() {
      if (pollTimer) return
      pollTimer = setInterval(() => this.refresh(), 2000)
    },
    stopPolling() {
      clearInterval(pollTimer)
      pollTimer = null
    },
  },
})
