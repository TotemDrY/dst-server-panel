<template>
  <div class="page dashboard-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">THE CONSTANT · 世界</div>
        <h1 class="page-title">世界总览</h1>
      </div>
      <div class="page-actions">
        <el-button size="small" :loading="statusLoading" @click="loadStatus(true)">刷新状态</el-button>
      </div>
    </div>

    <el-alert v-if="statusError" type="error" :closable="false" class="dashboard-alert"
              :title="`状态读取失败：${statusError}`" description="请检查面板服务与游戏进程，或点击“刷新状态”重试。" />
    <el-alert v-if="status && !status.game_installed" type="error" :closable="false" class="dashboard-alert"
              title="游戏服务端尚未安装完成" description="请等待管理员完成 DST 服务端下载（steamcmd app 343050）。" />
    <el-alert v-else-if="status && !status.has_token" type="warning" :closable="false" class="dashboard-alert">
      <template #title>
        尚未配置 Klei 服务器 Token，服务器无法上线。
        <el-link v-if="auth.can('settings.edit')" type="warning" @click="openToken">前往设置 →</el-link>
      </template>
    </el-alert>

    <el-alert v-if="restartState.status === 'running'" type="warning" :closable="false" class="dashboard-alert"
              :title="restartState.message" description="请等待分片就绪通知。" />

    <el-skeleton v-if="!status && statusLoading" animated :rows="6" class="dashboard-skeleton" />

    <SetupWizard v-if="status && (auth.can('server.update') || auth.can('settings.edit'))"
                 :status="status" @refresh="loadStatus(false)" />

    <section v-if="status" class="world-overview">
      <div class="world-emblem"><img src="/assets/dstui/icon_mapscroll.png?v=4" alt="" /></div>
      <div class="world-identity">
        <div class="page-eyebrow">当前开服存档</div>
        <h2>{{ saveStore.clusters.length ? status.cluster_name : '尚未创建存档' }}</h2>
        <div class="world-meta">{{ saveStore.clusters.length ? `游戏版本 ${status.version || '未知'}` : '完成上方向导后生成第一个世界' }}<span>·</span>森林与洞穴</div>
      </div>
      <div class="world-state" :class="operationRunning ? 'partial' : allRunning ? 'online' : anyRunning ? 'partial' : 'offline'">
        <span class="state-dot"></span>{{ operationRunning ? `世界${operationName}中` : allRunning ? '世界运行中' : anyRunning ? '部分分片运行' : '服务器已停止' }}
      </div>
      <div class="world-facts">
        <div><strong>{{ (status.game?.online && status.shards.Master.running) ? status.game.days ?? '--' : '--' }}</strong><span>生存天数</span></div>
        <div><strong>{{ (status.game?.online && status.shards.Master.running) ? seasonName(status.game.season) : '--' }}</strong><span>当前季节</span></div>
        <div><strong>{{ (status.game?.online && status.shards.Master.running) ? status.game.players_online ?? 0 : 0 }}</strong><span>在线玩家</span></div>
      </div>
      <div class="world-actions" v-if="auth.can('server.control')">
        <el-button v-if="!anyRunning" type="primary" size="large" :loading="acting" :disabled="operationRunning || !status.game_installed || !status.has_token" @click="act('start', 'all')">
          <el-icon><VideoPlay /></el-icon>启动世界
        </el-button>
        <template v-else>
          <el-button :loading="acting" :disabled="operationRunning" @click="act('restart', 'all')"><el-icon><RefreshRight /></el-icon>重启</el-button>
          <el-button type="danger" :loading="acting" :disabled="operationRunning" @click="confirmStop('all')"><el-icon><SwitchButton /></el-icon>停止</el-button>
        </template>
      </div>
    </section>

    <div v-if="status" class="realm-grid">
      <section class="realm-list">
        <div class="section-heading"><h2>世界分片</h2><small>SHARDS</small></div>
        <article v-for="s in ['Master', 'Caves']" :key="s" class="realm-row">
          <div class="realm-icon">
            <img :src="s === 'Master' ? '/assets/dstui/icon_evergreen.png?v=4' : '/assets/dstui/icon_worm.png?v=4'" alt="" />
          </div>
          <div class="realm-info">
            <div class="realm-name">{{ s === 'Master' ? '森林世界' : '洞穴世界' }}<small>{{ s }}</small></div>
            <template v-if="status.shards[s].running">
              <div class="realm-stats">
                <span>CPU <b>{{ status.shards[s].cpu }}%</b></span>
                <span>内存 <b>{{ fmtMb(status.shards[s].mem_mb) }}</b></span>
                <span>运行 <b>{{ uptime(status.shards[s].started_at) }}</b></span>
              </div>
              <div class="realm-technical">PID {{ status.shards[s].pid }} · 端口 {{ status.shards[s].port }}</div>
            </template>
            <div v-else class="realm-sleeping">{{ shardStarting(s) ? '分片正在启动，等待就绪' : '分片未启动' }}</div>
          </div>
          <div class="realm-side">
            <span class="running-label" :class="{ on: status.shards[s].running && !shardStarting(s), starting: shardStarting(s) }">
              {{ shardStarting(s) ? (operationName === '启动' ? '启动中' : '重启中') : status.shards[s].running ? '运行中' : '已停止' }}
            </span>
            <div v-if="auth.can('server.control')" class="realm-actions">
              <el-button v-if="!status.shards[s].running" size="small" type="primary" :loading="acting"
                         :disabled="operationRunning || !status.game_installed || !status.has_token" @click="act('start', s)">启动</el-button>
              <template v-else>
                <el-button size="small" text :loading="acting" :disabled="operationRunning" @click="act('restart', s)">重启</el-button>
                <el-button size="small" text type="danger" :loading="acting" :disabled="operationRunning" @click="confirmStop(s)">停止</el-button>
              </template>
            </div>
          </div>
        </article>
      </section>

      <section class="system-panel">
        <div class="section-heading"><h2>营地资源</h2><small>SYSTEM</small></div>
        <div class="resource-item">
          <div class="kv"><span>处理器</span><b>{{ status.system.cpu ?? 0 }}%</b></div>
          <el-progress :percentage="Math.min(100, Math.round(status.system.cpu ?? 0))"
                       :stroke-width="7" color="#d6b46b" :show-text="false" />
        </div>
        <div class="resource-item">
          <div class="kv"><span>内存</span><b>{{ fmtMb(status.system.mem_used_mb) }} / {{ fmtMb(status.system.mem_total_mb) }}</b></div>
          <el-progress :percentage="status.system.mem_percent ?? 0" :stroke-width="7"
                       :color="(status.system.mem_percent ?? 0) > 85 ? '#bd6c59' : '#91ad73'" :show-text="false" />
        </div>
        <div class="system-load"><span>系统负载</span><strong>{{ (status.system.load ?? 0).toFixed(2) }}</strong></div>
      </section>
    </div>

    <section class="monitor-panel">
      <el-tabs v-model="bottomTab">
        <el-tab-pane label="资源记录" name="metrics">
          <div class="toolbar">
            <el-radio-group v-model="metricHours" size="small" @change="loadMetrics">
              <el-radio-button :value="1">1 小时</el-radio-button>
              <el-radio-button :value="6">6 小时</el-radio-button>
              <el-radio-button :value="24">24 小时</el-radio-button>
            </el-radio-group>
            <div class="spacer" />
            <el-checkbox v-model="autoRefresh" size="small">自动刷新</el-checkbox>
          </div>
          <div ref="chartEl" class="metrics-chart" />
        </el-tab-pane>
        <el-tab-pane label="世界日志" name="logs">
          <div class="toolbar">
            <el-radio-group v-model="logShard" size="small" @change="loadLogs">
              <el-radio-button value="Master">森林</el-radio-button>
              <el-radio-button value="Caves">洞穴</el-radio-button>
            </el-radio-group>
            <el-button size="small" @click="loadLogs">刷新日志</el-button>
            <div class="spacer" />
            <el-checkbox v-model="logAuto" size="small">自动滚动</el-checkbox>
          </div>
          <div class="log-view" ref="logEl">{{ logs || '这里还没有新的世界记录。' }}</div>
        </el-tab-pane>
      </el-tabs>
    </section>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, nextTick, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight, SwitchButton, VideoPlay } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { api } from '../api'
import { useAuthStore } from '../store'
import { useServerStore } from '../serverStore'
import SetupWizard from '../components/SetupWizard.vue'

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

import { useSaveStore } from '../saveStore'
const saveStore = useSaveStore()
const auth = useAuthStore()
const serverStore = useServerStore()
const route = useRoute()
const router = useRouter()
const status = ref(null)
const restartState = computed(() => serverStore.job || {
  status: 'idle', operation: '', targets: [], restarted: [], message: '',
})
const statusLoading = ref(false)
const statusError = ref('')
const acting = ref(false)
const logs = ref('')
const logShard = ref('Master')
const logAuto = ref(true)
const logEl = ref(null)
const chartEl = ref(null)
const metricHours = ref(1)
const autoRefresh = ref(true)
const bottomTab = ref('metrics')
let chart = null
let timer = null
let statusRequestPending = false
let metricsRequestPending = false
let logsRequestPending = false
let metricsRefreshQueued = false
let logsRefreshQueued = false
let logsLoaded = false
let metricsSeries = null

const operationRunning = computed(() => restartState.value.status === 'running')
const operationName = computed(() => restartState.value.operation === 'start' ? '启动' : '重启')
const anyRunning = computed(() =>
  status.value && (status.value.shards.Master.running || status.value.shards.Caves.running))
const allRunning = computed(() =>
  status.value && status.value.shards.Master.running && status.value.shards.Caves.running)

function shardStarting(shard) {
  return operationRunning.value && restartState.value.targets.includes(shard) &&
    !restartState.value.restarted.includes(shard)
}

function fmtMb(mb) {
  if (mb === undefined || mb === null) return '—'
  return mb >= 1024 ? (mb / 1024).toFixed(2) + ' GB' : Math.round(mb) + ' MB'
}

function uptime(startedAt) {
  if (!startedAt) return '—'
  const seconds = Math.floor(Date.now() / 1000 - startedAt)
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return hours > 0 ? `${hours}时${minutes}分` : `${minutes}分${seconds % 60}秒`
}

function seasonName(season) {
  return { autumn: '秋', winter: '冬', spring: '春', summer: '夏' }[season] || season || '—'
}

async function loadStatus(showLoading = true) {
  if (statusRequestPending) return
  statusRequestPending = true
  if (showLoading) statusLoading.value = true
  try {
    status.value = await api('/server/status')
    if (saveStore.activeDir !== status.value.cluster_name) await saveStore.refresh()
    statusError.value = ''
  } catch (e) {
    statusError.value = e.message
  } finally {
    statusRequestPending = false
    if (showLoading) statusLoading.value = false
  }
}

async function openToken() {
  const target = status.value.cluster_name
  try {
    await saveStore.refresh()
    if (target !== saveStore.activeDir) {
      ElMessage.warning('开服存档刚刚发生变化，请重新核对')
      return loadStatus()
    }
    saveStore.setWorking(target)
    await router.push({ path: '/settings', query: { section: 'token' } })
  } catch (e) { ElMessage.error(e.message) }
}

async function act(action, shard, target = status.value.cluster_name) {
  if (action === 'restart') {
    const label = { all: '森林与洞穴', Master: '森林', Caves: '洞穴' }[shard]
    try {
      await ElMessageBox.confirm(`将保存并重启 ${target} 的${label}，在线玩家会断开连接。确定继续？`,
        '重启服务器', { type: 'warning', confirmButtonText: '保存并重启', cancelButtonText: '取消' })
    } catch { return }
  }
  acting.value = true
  try {
    const result = await api(`/server/${action}`, { method: 'POST', body: { shard, cluster: target } })
    if (action === 'start' || action === 'restart') {
      serverStore.track(result)
      ElMessage.info(action === 'start' ? '服务器正在启动，分片就绪后会自动提示' : '服务器正在重启，完成后会自动提示')
      loadStatus(false)
    } else {
      ElMessage.success('停止指令已执行')
      setTimeout(() => loadStatus(false), 2000)
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    acting.value = false
  }
}

function clearRestartQuery() {
  if (!route.query.restart) return
  const query = { ...route.query }
  delete query.restart
  router.replace({ path: route.path, query })
}

function confirmStop(shard) {
  const target = status.value.cluster_name
  ElMessageBox.confirm(
    shard === 'all' ? '将保存并停止所有分片，确定？' : `将保存并停止 ${shard} 分片，确定？`,
    '停止服务器', { type: 'warning', confirmButtonText: '停止', cancelButtonText: '取消' })
    .then(() => act('stop', shard, target)).catch(() => {})
}

async function loadLogs() {
  if (logsRequestPending) {
    logsRefreshQueued = true
    return
  }
  logsRequestPending = true
  try {
    const { log } = await api(`/server/logs?shard=${logShard.value}&lines=300`)
    logs.value = log
    logsLoaded = true
    if (logAuto.value) {
      await nextTick()
      if (logEl.value) logEl.value.scrollTop = logEl.value.scrollHeight
    }
  } catch { } finally {
    logsRequestPending = false
    if (logsRefreshQueued) {
      logsRefreshQueued = false
      loadLogs()
    }
  }
}

async function loadMetrics() {
  if (metricsRequestPending) {
    metricsRefreshQueued = true
    return
  }
  metricsRequestPending = true
  try {
    const { series } = await api(`/server/metrics?hours=${metricHours.value}`)
    metricsSeries = series
    if (bottomTab.value === 'metrics' && chartEl.value) renderChart(series)
  } catch { } finally {
    metricsRequestPending = false
    if (metricsRefreshQueued) {
      metricsRefreshQueued = false
      loadMetrics()
    }
  }
}

function renderChart(series) {
  if (!chart) chart = echarts.init(chartEl.value)
  const names = { Master: '森林 CPU', Caves: '洞穴 CPU', system: '整机 CPU' }
  const colors = { Master: '#e0bd71', Caves: '#a9c68b', system: '#da8b78' }
  const shards = ['Master', 'Caves', 'system']
  chart.setOption({
    backgroundColor: 'transparent',
    textStyle: { color: '#b9a581', fontFamily: 'LXGW WenKai' },
    tooltip: {
      trigger: 'axis', backgroundColor: '#2a1e12', borderColor: '#8a6d3d',
      textStyle: { color: '#f1e3c1' },
    },
    legend: { data: shards.map(s => names[s]), textStyle: { color: '#c9b893' }, top: 8 },
    grid: { left: 48, right: 54, top: 48, bottom: 32 },
    xAxis: {
      type: 'time', axisLine: { lineStyle: { color: '#80683f' } },
      axisLabel: { color: '#b9a581' }, splitLine: { show: false },
    },
    yAxis: [
      { type: 'value', name: 'CPU %', min: 0, nameTextStyle: { color: '#b9a581' },
        axisLabel: { color: '#b9a581' }, splitLine: { lineStyle: { color: 'rgba(190,151,83,.16)' } } },
      { type: 'value', name: '内存 MB', nameTextStyle: { color: '#b9a581' },
        axisLabel: { color: '#b9a581' }, splitLine: { show: false } },
    ],
    series: [
      ...shards.map(s => ({
        name: names[s], type: 'line', showSymbol: false, smooth: true,
        lineStyle: { color: colors[s], width: 2 }, itemStyle: { color: colors[s] },
        data: (series[s] || []).map(p => [p.ts * 1000, p.cpu]),
      })),
      ...shards.filter(s => s !== 'system').map(s => ({
        name: (s === 'Master' ? '森林' : '洞穴') + ' 内存', type: 'line', yAxisIndex: 1,
        showSymbol: false, smooth: true, lineStyle: { type: 'dashed', color: '#9b896c' },
        itemStyle: { color: '#9b896c' },
        data: (series[s] || []).map(p => [p.ts * 1000, p.mem_mb]),
      })),
    ],
  }, true)
}

function resizeChart() { chart?.resize() }

watch(bottomTab, async tab => {
  await nextTick()
  if (tab === 'logs') {
    if (!logsLoaded) loadLogs()
    return
  }
  if (metricsSeries) renderChart(metricsSeries)
  else loadMetrics()
})

watch(() => serverStore.job?.status, (next, previous) => {
  if (next === previous) return
  loadStatus(false)
  if (next === 'success' && previous === 'running') clearRestartQuery()
})
watch(() => serverStore.job?.current_shard, (next, previous) => {
  if (next !== previous) loadStatus(false)
})

onMounted(() => {
  const completionMessage = {
    'world-settings': '重启完成，修改已应用',
    migration: '重启完成，迁移配置已应用',
  }[route.query.restart] || ''
  if (completionMessage) serverStore.setCompletionMessage(completionMessage)
  serverStore.refresh()
  loadStatus(true)
  loadMetrics()
  timer = setInterval(() => {
    if (document.hidden || !autoRefresh.value) return
    loadStatus(false)
    if (bottomTab.value === 'metrics') loadMetrics()
    else loadLogs()
  }, 15000)
  window.addEventListener('resize', resizeChart)
})

onBeforeUnmount(() => {
  clearInterval(timer)
  window.removeEventListener('resize', resizeChart)
  chart?.dispose()
})
</script>

<style scoped>
.dashboard-alert { margin-bottom: 16px; }
.dashboard-skeleton { padding: 24px; background: rgba(30, 21, 12, .38); }
.world-overview {
  display: grid;
  grid-template-columns: auto minmax(190px, 1fr) auto auto;
  align-items: center;
  gap: 18px 24px;
  padding: 20px 24px;
  background: rgba(28, 19, 11, .56);
  border-top: 1px solid var(--line-soft);
  border-bottom: 1px solid var(--line-soft);
}
.world-emblem { width: 70px; height: 70px; display: grid; place-items: center; border: 1px solid var(--line); background: #291d11; }
.world-emblem img { width: 52px; height: 52px; object-fit: contain; }
.world-identity h2 { margin: 3px 0 5px; color: var(--cream); font: 34px 'Belisa Plumilla', 'LXGW WenKai', serif; letter-spacing: 2px; }
.world-meta { color: var(--text-dim); font-size: 13px; }
.world-meta span { margin: 0 8px; color: var(--line); }
.world-state { display: flex; align-items: center; gap: 7px; white-space: nowrap; font-size: 13px; }
.world-state.online { color: var(--success); }
.world-state.partial { color: var(--gold-bright); }
.world-state.offline { color: var(--text-dim); }
.state-dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; box-shadow: 0 0 8px currentColor; }
.world-facts { display: grid; grid-template-columns: repeat(3, minmax(62px, 1fr)); gap: 28px; }
.world-facts > div { min-width: 62px; display: flex; flex-direction: column; align-items: center; text-align: center; }
.world-facts strong {
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--cream);
  font: 500 28px/1 'LXGW WenKai', serif;
  font-variant-numeric: tabular-nums;
}
.world-facts span { height: 16px; margin-top: 6px; color: var(--muted); font-size: 12px; line-height: 16px; white-space: nowrap; }
.world-actions { grid-column: 3 / -1; display: flex; justify-content: flex-end; gap: 8px; }
.world-actions .el-button + .el-button { margin-left: 0; }
.world-actions .el-icon { margin-right: 6px; }
.realm-grid { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(260px, .8fr); gap: 18px; margin: 20px 0; }
.realm-list, .system-panel, .monitor-panel { padding: 20px; background: rgba(30, 21, 12, .38); border: 1px solid var(--line-soft); }
.realm-row { display: flex; align-items: center; gap: 15px; padding: 16px 8px; border-top: 1px solid var(--line-soft); }
.realm-icon { width: 48px; height: 48px; flex-shrink: 0; display: grid; place-items: center; }
.realm-icon img { width: 42px; height: 42px; object-fit: contain; }
.realm-info { flex: 1; min-width: 0; }
.realm-name { color: var(--cream); font-size: 17px; }
.realm-name small { margin-left: 10px; color: var(--muted); font: 11px 'Belisa Plumilla', serif; }
.realm-stats { display: flex; gap: 6px 18px; flex-wrap: wrap; margin-top: 8px; color: var(--text-dim); font-size: 12px; }
.realm-stats b { margin-left: 4px; color: var(--text); font-weight: 500; }
.realm-technical { margin-top: 5px; color: var(--muted); font: 11px ui-monospace, monospace; }
.realm-sleeping { margin-top: 8px; color: var(--muted); }
.realm-side { display: flex; flex-direction: column; align-items: flex-end; gap: 9px; }
.running-label { color: var(--muted); font-size: 12px; }
.running-label.on { color: var(--success); }
.running-label.starting { color: var(--gold-bright); }
.realm-actions { display: flex; gap: 4px; }
.realm-actions .el-button + .el-button { margin-left: 0; }
.resource-item { margin: 20px 0; }
.system-load { display: flex; align-items: baseline; justify-content: space-between; padding-top: 16px; border-top: 1px solid var(--line-soft); color: var(--text-dim); }
.system-load strong { color: var(--cream); font: 31px 'Belisa Plumilla', serif; }
.monitor-panel { padding-bottom: 8px; }
.metrics-chart { height: 300px; }
@media (max-width: 1100px) {
  .world-overview { grid-template-columns: auto 1fr auto; }
  .world-facts { grid-column: 1 / 3; }
  .world-actions { grid-column: 3; }
  .realm-grid { grid-template-columns: 1fr; }
}
@media (max-width: 680px) {
  .world-overview { grid-template-columns: auto 1fr; padding: 16px; gap: 14px; }
  .world-emblem { width: 54px; height: 54px; }
  .world-emblem img { width: 42px; height: 42px; }
  .world-identity h2 { font-size: 27px; }
  .world-state { grid-column: 1 / -1; }
  .world-facts { grid-column: 1 / -1; gap: 8px; }
  .world-actions { grid-column: 1 / -1; }
  .world-actions .el-button { flex: 1; }
  .realm-list, .system-panel, .monitor-panel { padding: 14px; }
  .realm-row { align-items: flex-start; padding-inline: 0; }
  .realm-stats { gap: 3px 12px; }
  .realm-technical { line-height: 1.6; }
  .realm-side { align-self: center; }
  .metrics-chart { height: 260px; }
}
</style>
