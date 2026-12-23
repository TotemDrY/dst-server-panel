<template>
  <div class="page audit-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">OPERATION HISTORY</div>
        <h1 class="page-title">运维记录</h1>
        <div class="page-desc">记录最近 200 项写操作及结果；不保存密码、Token 或指令正文。</div>
      </div>
      <div class="page-actions">
        <el-input v-model="query" clearable placeholder="搜索用户或操作" class="audit-search" />
        <el-button :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="loadError" type="error" :closable="false" :title="loadError" class="audit-alert">
      <el-button @click="load">重新加载</el-button>
    </el-alert>
    <section class="audit-panel">
      <el-table :data="filteredEntries" v-loading="loading" empty-text="还没有运维记录" class="mobile-cards audit-table">
        <el-table-column label="时间" width="180" class-name="audit-time-column">
          <template #default="{ row }">{{ formatTime(row.ts) }}</template>
        </el-table-column>
        <el-table-column prop="username" label="用户" width="130" class-name="audit-user-column" />
        <el-table-column prop="action" label="操作" min-width="190" class-name="audit-action-column" />
        <el-table-column label="结果" width="90" class-name="audit-result-column">
          <template #default="{ row }">
            <el-tag :type="row.success ? 'success' : 'danger'">{{ row.success ? '成功' : `失败 ${row.status_code}` }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="请求" min-width="250" class-name="audit-path-column">
          <template #default="{ row }"><span class="mono">{{ row.method }} {{ row.path || '系统任务' }}</span></template>
        </el-table-column>
      </el-table>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'

const entries = ref([])
const loading = ref(false)
const loadError = ref('')
const query = ref('')
const filteredEntries = computed(() => {
  const text = query.value.trim().toLowerCase()
  return entries.value.filter(row => !text ||
    `${row.username} ${row.action} ${row.method} ${row.path}`.toLowerCase().includes(text))
})

function formatTime(timestamp) {
  return new Date(timestamp * 1000).toLocaleString('zh-CN')
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    entries.value = (await api('/audit?limit=200')).entries
  } catch (e) {
    loadError.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.audit-search { width: 230px; }
.audit-alert { margin-bottom: 16px; }
.audit-panel { padding: 20px; background: rgba(29, 20, 12, .35); border: 1px solid var(--line-soft); }
.audit-path-column .mono { color: var(--text-dim); font-size: 12px; }
@media (max-width: 760px) {
  .audit-search { width: 100%; }
  .audit-panel { padding: 12px 8px; }
  .audit-table :deep(.el-table__row) { grid-template-columns: 1fr auto; border-bottom: 1px solid var(--line-soft); }
  .audit-table :deep(.audit-time-column), .audit-table :deep(.audit-action-column),
  .audit-table :deep(.audit-path-column) { grid-column: 1 / -1; }
  .audit-table :deep(.audit-time-column), .audit-table :deep(.audit-path-column) { color: var(--muted); font-size: 12px; }
  .audit-table :deep(.audit-user-column) { grid-column: 1; }
  .audit-table :deep(.audit-result-column) { grid-column: 2; grid-row: 2; }
}
</style>
