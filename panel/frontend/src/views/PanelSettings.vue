<template>
  <div class="page panel-settings-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">PANEL ADMINISTRATION</div>
        <h1 class="page-title">设置</h1>
        <div class="page-desc">游戏文件与面板运行选项</div>
      </div>
    </div>

    <div class="server-settings-layout">
      <aside class="server-settings-nav">
        <button v-if="auth.can('server.update')" :class="{ active: activeSection === 'update' }" @click="activeSection = 'update'">
          <img src="/assets/dstui/icon_gears.png?v=4" alt="" /><span>游戏更新<small>STEAMCMD</small></span>
        </button>
        <button v-if="auth.can('settings.edit')" :class="{ active: activeSection === 'panel' }" @click="activeSection = 'panel'">
          <img src="/assets/dstui/icon_book_brimstone.png?v=4" alt="" /><span>面板设置<small>自动启动</small></span>
        </button>
        <button v-if="auth.can('server.control')" :class="{ active: activeSection === 'schedule' }" @click="activeSection = 'schedule'">
          <img src="/assets/dstui/icon_gears.png?v=4" alt="" /><span>定时重启<small>SCHEDULE</small></span>
        </button>
      </aside>

      <section v-if="activeSection === 'panel'" class="server-settings-content" v-loading="loadingPanel">
        <div class="section-heading"><h2>面板设置</h2><small>AUTOMATION</small></div>
        <el-alert v-if="loadError" type="error" :closable="false" :title="loadError">
          <el-button @click="loadPanel">重新加载</el-button>
        </el-alert>
        <template v-else-if="panelLoaded">
          <div class="panel-setting-row">
            <div><strong>面板启动时自动开服</strong><p>宿主机或面板服务重启后，自动拉起游戏分片。</p></div>
            <el-switch v-model="panelCfg.auto_start_shards" :disabled="savingPanel" />
          </div>
          <div class="panel-setting-row">
            <div><strong>切换开服存档</strong><p>停服后，前往存档列表，在对应行点击“设为开服存档”。</p></div>
          </div>
          <div class="settings-save-bar"><span></span><el-button type="primary" :loading="savingPanel" @click="savePanel">保存面板设置</el-button></div>
        </template>
      </section>

      <section v-else-if="activeSection === 'schedule'" class="server-settings-content" v-loading="loadingSchedule">
        <div class="section-heading"><h2>每日定时重启</h2><small>SCHEDULED RESTART</small></div>
        <div class="panel-setting-row">
          <div><strong>启用每日重启</strong><p>仅在服务器运行时执行；原本停服时会跳过并留下运维记录。</p></div>
          <el-switch v-model="scheduleCfg.enabled" :disabled="savingSchedule" />
        </div>
        <div class="schedule-fields">
          <el-form label-position="top">
            <el-form-item :label="`重启时间（${scheduleCfg.server_timezone || '服务器本地时间'}）`">
              <el-input v-model="scheduleCfg.time" type="time" :disabled="savingSchedule" />
            </el-form-item>
            <el-form-item label="提前公告（分钟，0 表示不公告）">
              <el-input-number v-model="scheduleCfg.notice_minutes" :min="0" :max="30" :disabled="savingSchedule" />
            </el-form-item>
          </el-form>
        </div>
        <p v-if="scheduleCfg.enabled && scheduleCfg.next_run" class="schedule-next">
          下次执行：{{ formatTime(scheduleCfg.next_run) }}
        </p>
        <div class="settings-save-bar"><span>重启会先保存世界，森林与洞穴都会重启，在线玩家将断开连接。</span>
          <el-button type="primary" :loading="savingSchedule" :disabled="!scheduleLoaded" @click="saveSchedule">保存定时重启</el-button>
        </div>
      </section>

      <section v-else-if="activeSection === 'update'" class="server-settings-content">
        <div class="section-heading"><h2>游戏版本与更新</h2><small>STEAMCMD · APP 343050</small></div>
        <div class="game-version-grid">
          <div><span>当前安装版本</span><strong>{{ gameVersion.installed || '未安装' }}</strong><small>本地 Build ID</small></div>
          <div><span>Steam 最新版本</span><strong>{{ gameVersion.latest || '尚未检查' }}</strong><small>公开分支 Build ID</small></div>
        </div>
        <div class="version-check-result">
          <el-tag :type="versionTagType">{{ versionStatusText }}</el-tag>
          <span v-if="gameVersion.checked_at">最近检查：{{ formatTime(gameVersion.checked_at) }}</span>
        </div>
        <el-alert v-if="gameVersion.running_shards?.length" type="warning" :closable="false" class="game-update-alert"
                  :title="`游戏分片正在运行（${gameVersion.running_shards.join('、')}），请先到总览停止服务器。`" />
        <el-alert v-else type="info" :closable="false" class="game-update-alert"
                  title="更新和完整性检查都不会删除游戏存档，操作期间无法启动游戏。完整性检查会修复缺失或损坏的游戏文件。" />
        <div class="game-update-actions">
          <el-button :loading="checkingVersion" :disabled="gameVersion.updating" @click="checkGameVersion">检查最新版本</el-button>
          <el-button v-if="!gameVersion.game_installed" type="primary" :loading="gameVersion.updating"
                     :disabled="gameVersion.updating || !!gameVersion.running_shards?.length" @click="confirmGameOperation('update')">
            安装游戏服务端
          </el-button>
          <template v-else>
            <el-tooltip :content="updateDisabledReason" :disabled="!updateDisabledReason" placement="top">
              <span class="update-button-wrapper">
                <el-button type="primary" :loading="gameVersion.updating && gameVersion.operation === 'update'"
                           :disabled="gameVersion.updating || !gameVersion.update_available || !!gameVersion.running_shards?.length"
                           @click="confirmGameOperation('update')">更新游戏</el-button>
              </span>
            </el-tooltip>
            <el-button :loading="gameVersion.updating && gameVersion.operation === 'validate'"
                       :disabled="gameVersion.updating || !!gameVersion.running_shards?.length" @click="confirmGameOperation('validate')">
              检查完整性
            </el-button>
          </template>
        </div>
        <div v-if="updateState.status !== 'idle'" class="game-update-progress">
          <div class="game-update-message">
            <strong :class="updateState.status">{{ updateState.message }}</strong>
            <span v-if="updateState.status === 'running'">第 {{ updateState.attempt }}/{{ updateState.max_attempts }} 次尝试</span>
          </div>
          <pre ref="updateLogEl" class="game-update-log">{{ updateLogText }}</pre>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useAuthStore } from '../store'
import { useDraftGuard } from '../draft'

const auth = useAuthStore()
const route = useRoute()
const activeSection = ref(route.query.section === 'schedule' && auth.can('server.control') ? 'schedule' :
  route.query.section === 'panel' && auth.can('settings.edit') ? 'panel' :
  auth.can('server.update') ? 'update' : auth.can('settings.edit') ? 'panel' : 'schedule')
const panelCfg = reactive({ auto_start_shards: false })
const panelInitial = ref(false)
const panelLoaded = ref(false)
const loadingPanel = ref(false)
const savingPanel = ref(false)
const loadError = ref('')
const scheduleCfg = reactive({ enabled: false, time: '04:00', notice_minutes: 5, next_run: null, server_timezone: '' })
const scheduleInitial = ref('')
const scheduleLoaded = ref(false)
const loadingSchedule = ref(false)
const savingSchedule = ref(false)
const gameVersion = ref({ running_shards: [] })
const checkingVersion = ref(false)
const updateState = reactive({ status: 'idle', attempt: 0, max_attempts: 3, message: '', log: [] })
const updateLogEl = ref(null)
let updatePoll = null

const updateLogText = computed(() => updateState.log.join('\n') || '正在等待 SteamCMD 输出…')
const versionStatusText = computed(() => {
  if (gameVersion.value.updating) return gameVersion.value.operation === 'validate' ? '正在检查完整性' : '游戏更新中'
  if (!gameVersion.value.game_installed) return '游戏服务端尚未安装'
  if (gameVersion.value.update_available) return '发现可用更新'
  if (gameVersion.value.latest && gameVersion.value.installed === gameVersion.value.latest) return '当前已是最新版本'
  return '尚未检查最新版本'
})
const versionTagType = computed(() => {
  if (gameVersion.value.updating || gameVersion.value.update_available) return 'warning'
  if (gameVersion.value.latest && gameVersion.value.installed === gameVersion.value.latest) return 'success'
  return 'info'
})
const updateDisabledReason = computed(() => {
  if (gameVersion.value.updating) return '已有游戏文件任务正在进行'
  if (gameVersion.value.running_shards?.length) return '请先停止服务器'
  if (!gameVersion.value.latest) return '请先检查最新版本'
  if (!gameVersion.value.update_available) return '当前已是最新版本'
  return ''
})

function scheduleSnapshot() {
  return JSON.stringify({ enabled: scheduleCfg.enabled, time: scheduleCfg.time, notice_minutes: scheduleCfg.notice_minutes })
}

useDraftGuard(() => (panelLoaded.value && panelCfg.auto_start_shards !== panelInitial.value) ||
  (scheduleLoaded.value && scheduleSnapshot() !== scheduleInitial.value),
  () => savingPanel.value || savingSchedule.value)

async function loadPanel() {
  if (!auth.can('settings.edit')) return
  loadingPanel.value = true
  loadError.value = ''
  try {
    const result = await api('/cluster/panel')
    panelCfg.auto_start_shards = result.config.auto_start_shards
    panelInitial.value = panelCfg.auto_start_shards
    panelLoaded.value = true
  } catch (e) {
    panelLoaded.value = false
    loadError.value = e.message
  } finally {
    loadingPanel.value = false
  }
}

async function savePanel() {
  savingPanel.value = true
  try {
    const result = await api('/cluster/panel', { method: 'PUT', body: { ...panelCfg } })
    panelInitial.value = panelCfg.auto_start_shards
    ElMessage.success(result.message)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingPanel.value = false
  }
}

async function loadSchedule() {
  if (!auth.can('server.control')) return
  loadingSchedule.value = true
  try {
    Object.assign(scheduleCfg, await api('/server/schedule'))
    scheduleInitial.value = scheduleSnapshot()
    scheduleLoaded.value = true
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingSchedule.value = false
  }
}

async function saveSchedule() {
  savingSchedule.value = true
  try {
    Object.assign(scheduleCfg, await api('/server/schedule', { method: 'PUT', body: {
      enabled: scheduleCfg.enabled, time: scheduleCfg.time, notice_minutes: scheduleCfg.notice_minutes,
    } }))
    scheduleInitial.value = scheduleSnapshot()
    ElMessage.success('定时重启已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingSchedule.value = false
  }
}

function formatTime(timestamp) {
  return new Date(timestamp * 1000).toLocaleString('zh-CN')
}

async function loadGameVersion() {
  try {
    gameVersion.value = await api('/server/version')
    if (gameVersion.value.updating) {
      await refreshUpdateStatus()
      startUpdatePolling()
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function checkGameVersion() {
  checkingVersion.value = true
  try {
    gameVersion.value = await api('/server/version/check', { method: 'POST' })
    ElMessage.success(gameVersion.value.update_available ? `发现新版本 ${gameVersion.value.latest}` : '当前游戏已是最新版本')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    checkingVersion.value = false
  }
}

async function confirmGameOperation(operation) {
  const validating = operation === 'validate'
  try {
    await ElMessageBox.confirm(
      validating
        ? '将通过 SteamCMD 检查并修复缺失或损坏的游戏文件。操作期间无法启动服务器，确定继续？'
        : '将通过 SteamCMD 下载并更新游戏文件。更新期间无法启动服务器，确定继续？',
      validating ? '检查游戏文件完整性' : '更新游戏服务端',
      { type: 'warning', confirmButtonText: validating ? '开始检查' : '开始更新', cancelButtonText: '取消' })
    const status = await api('/server/update', { method: 'POST', body: { operation } })
    Object.assign(updateState, status)
    gameVersion.value = status.version
    startUpdatePolling()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message)
  }
}

function startUpdatePolling() {
  clearInterval(updatePoll)
  updatePoll = setInterval(refreshUpdateStatus, 2000)
}

async function refreshUpdateStatus() {
  try {
    const status = await api('/server/update')
    Object.assign(updateState, status)
    gameVersion.value = status.version
    if (status.status !== 'running') {
      clearInterval(updatePoll)
      updatePoll = null
      if (status.status === 'success') ElMessage.success(status.message)
      if (status.status === 'failed') ElMessage.error(status.message)
    }
  } catch (e) {
    clearInterval(updatePoll)
    updatePoll = null
    ElMessage.error(e.message)
  }
}

watch(updateLogText, async () => {
  await nextTick()
  if (updateLogEl.value) updateLogEl.value.scrollTop = updateLogEl.value.scrollHeight
})

onMounted(() => {
  if (auth.can('settings.edit')) loadPanel()
  if (auth.can('server.control')) loadSchedule()
  if (auth.can('server.update')) loadGameVersion()
})
onBeforeUnmount(() => clearInterval(updatePoll))
</script>

<style scoped>
.server-settings-layout { min-height: 500px; display: grid; grid-template-columns: 230px minmax(0, 1fr); border: 1px solid var(--line-soft); }
.server-settings-nav { padding: 16px 12px; background: rgba(28, 19, 11, .46); border-right: 1px solid var(--line-soft); }
.server-settings-nav button {
  width: 100%; display: flex; align-items: center; gap: 12px; padding: 13px 10px; color: var(--text-dim);
  background: transparent; border: 0; border-bottom: 1px solid var(--line-soft); cursor: pointer; text-align: left;
}
.server-settings-nav button:hover { color: var(--gold-bright); background: rgba(215, 174, 99, .06); }
.server-settings-nav button.active { color: var(--gold-bright); background: rgba(215, 174, 99, .12); box-shadow: 2px 0 var(--gold) inset; }
.server-settings-nav img { width: 34px; height: 34px; object-fit: contain; }
.server-settings-nav button span { font-size: 16px; }
.server-settings-nav button small { display: block; margin-top: 3px; color: var(--muted); font: 10px 'Belisa Plumilla', 'LXGW WenKai', serif; letter-spacing: 1px; }
.server-settings-content { min-width: 0; padding: 24px 28px; }
.settings-save-bar { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--line-soft); }
.panel-setting-row { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 20px 0; border-bottom: 1px solid var(--line-soft); }
.panel-setting-row strong { color: var(--cream); font-size: 17px; font-weight: 500; }
.panel-setting-row p { margin: 6px 0 0; color: var(--muted); line-height: 1.6; }
.schedule-fields { max-width: 440px; padding-top: 18px; }
.schedule-next { color: var(--success); }
.game-version-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.game-version-grid > div { padding: 20px; border: 1px solid var(--line-soft); background: rgba(28, 19, 11, .4); }
.game-version-grid span, .game-version-grid small { display: block; color: var(--muted); }
.game-version-grid strong { display: block; margin: 10px 0 7px; color: var(--cream); font: 500 27px ui-monospace, monospace; overflow-wrap: anywhere; }
.game-version-grid small { font-size: 11px; }
.version-check-result { display: flex; align-items: center; gap: 14px; margin: 16px 0; color: var(--muted); font-size: 12px; }
.game-update-alert { margin-bottom: 16px; }
.game-update-actions { display: flex; gap: 10px; }
.update-button-wrapper { display: inline-flex; }
.game-update-progress { margin-top: 22px; }
.game-update-message { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 10px; color: var(--muted); font-size: 12px; }
.game-update-message strong { color: var(--gold-bright); font-weight: 500; }
.game-update-message strong.success { color: var(--success); }
.game-update-message strong.failed { color: var(--danger); }
.game-update-log { height: 280px; margin: 0; padding: 14px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; color: #c9b893; background: #110d08; border: 1px solid var(--line-soft); font: 12px/1.65 ui-monospace, monospace; }
@media (max-width: 850px) {
  .server-settings-layout { grid-template-columns: 190px minmax(0, 1fr); }
  .server-settings-content { padding: 20px; }
}
@media (max-width: 640px) {
  .server-settings-layout { display: block; }
  .server-settings-nav { display: flex; overflow-x: auto; padding: 7px; border-right: 0; border-bottom: 1px solid var(--line-soft); }
  .server-settings-nav button { width: auto; min-width: 154px; flex-shrink: 0; gap: 10px; border-bottom: 0; }
  .server-settings-nav button span { white-space: nowrap; }
  .server-settings-content { padding: 18px 12px; }
  .settings-save-bar { align-items: flex-start; flex-direction: column; }
  .game-version-grid { grid-template-columns: 1fr; }
  .game-update-actions, .game-update-message { align-items: flex-start; flex-direction: column; }
}
</style>
