<template>
  <div class="page players-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">SURVIVORS</div>
        <h1 class="page-title">玩家管理</h1>
        <div class="page-desc">当前开服：{{ saveStore.activeName }} · {{ saveStore.activeDir }}</div>
      </div>
      <div class="page-actions">
        <span class="online-count"><i></i>{{ online.length }} 人在线</span>
        <el-button size="small" :loading="loadingOnline" @click="refreshPlayers">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="onlineError" :title="onlineError" type="warning" :closable="false" />
    <div class="players-layout">
      <aside class="online-list" v-loading="loadingOnline">
        <div class="online-list-title">正在冒险</div>
        <div v-if="!online.length" class="online-empty">
          <img src="/assets/dstui/icon_wilson.png?v=4" alt="" />
          <p>当前没有玩家在线</p>
        </div>
        <button v-for="row in online" :key="row.userid" class="player-row"
                :class="{ active: selectedPlayer?.userid === row.userid }" @click="selectedPlayer = row">
          <span class="player-avatar"><img src="/assets/dstui/icon_wilson.png?v=4" alt="" /></span>
          <span><strong>{{ row.name }}</strong><small>{{ notes[row.userid] || row.userid }}</small></span>
          <em>{{ row.ping }} ms</em>
        </button>
      </aside>

      <section v-if="selectedPlayer" class="player-detail">
        <div class="player-portrait"><img src="/assets/dstui/icon_wilson.png?v=4" alt="" /></div>
        <div class="page-eyebrow">SURVIVOR PROFILE</div>
        <h2>{{ selectedPlayer.name }}</h2>
        <div class="player-note">{{ notes[selectedPlayer.userid] || '暂无备注' }}</div>
        <div class="player-facts">
          <div class="kv"><span>Klei ID</span><b class="mono">{{ selectedPlayer.userid }}</b></div>
          <div class="kv"><span>网络延迟</span><b>{{ selectedPlayer.ping }} ms</b></div>
          <div class="kv"><span>当前状态</span><b class="online-text">正在世界中</b></div>
        </div>
        <div v-if="auth.can('players.manage')" class="player-actions">
          <el-button size="small" @click="editNote(selectedPlayer)">编辑备注</el-button>
          <el-button size="small" :disabled="!editable('whitelist')" @click="addToList(selectedPlayer, 'whitelist')">加入白名单</el-button>
          <el-button size="small" type="warning" @click="kickPlayer(selectedPlayer)">踢出世界</el-button>
          <el-button size="small" type="danger" @click="banPlayer(selectedPlayer)">封禁玩家</el-button>
        </div>
      </section>
      <el-empty v-else :description="online.length ? '选择玩家查看详情' : '当前没有玩家在线'" />
    </div>

    <section class="history-panel">
      <div class="section-heading">
        <h2>历史玩家</h2><small>当前开服存档 · 最近 500 人</small>
        <div class="spacer" />
        <el-input v-model="historyQuery" clearable placeholder="搜索名称或 Klei ID" class="history-search" />
      </div>
      <el-alert v-if="historyError" :title="historyError" type="warning" :closable="false" />
      <el-table :data="historyPlayers" v-loading="historyLoading" empty-text="还没有历史玩家记录" class="mobile-cards history-table">
        <el-table-column label="玩家" min-width="180" class-name="history-name-column">
          <template #default="{ row }"><strong>{{ row.name }}</strong><small class="history-id mono">{{ row.userid }}</small></template>
        </el-table-column>
        <el-table-column label="状态" width="90" class-name="history-status-column">
          <template #default="{ row }"><el-tag :type="row.online ? 'success' : 'info'">{{ row.online ? '在线' : '离线' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="首次见到" width="180" class-name="history-first-column">
          <template #default="{ row }">{{ formatTime(row.first_seen) }}</template>
        </el-table-column>
        <el-table-column label="最后在线" width="180" class-name="history-last-column">
          <template #default="{ row }">{{ formatTime(row.last_seen) }}</template>
        </el-table-column>
        <el-table-column v-if="auth.can('players.manage')" label="操作" width="270" align="right" class-name="history-actions-column">
          <template #default="{ row }">
            <el-button size="small" text @click="editNote(row)">备注</el-button>
            <el-button size="small" text :disabled="!editable('whitelist')" @click="addToList(row, 'whitelist')">加入白名单</el-button>
            <el-button size="small" text type="danger" :disabled="!editable('blocklist')" @click="addToList(row, 'blocklist')">加入黑名单</el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section class="access-panel">
      <el-tabs v-model="activeList">
        <el-tab-pane v-for="(label, key) in listNames" :key="key" :label="label" :name="key">
          <div v-if="listError[key] || (meta[key] && meta[key].cluster !== saveStore.activeDir)" class="list-error">
            <span>{{ listError[key] || '开服存档已切换，此处内容属于 ' + meta[key].cluster }}</span>
            <el-button size="small" @click="retryList(key)">{{ dirty[key] ? '放弃草稿并重载' : '重新加载' }}</el-button>
          </div>
          <div v-if="pending[key]">正在载入{{ label }}…</div>
          <template v-else-if="meta[key]">
          <div class="access-toolbar">
            <el-input v-model="newId[key]" placeholder="输入 Klei ID（KU_ 开头）" class="access-input"
                      :disabled="!editable(key)" @keyup.enter="addId(key)" />
            <el-button type="primary" :disabled="!editable(key)" @click="addId(key)">添加 ID</el-button>
            <div class="spacer" />
            <span v-if="dirty[key]" class="unsaved-hint">名单有未保存的更改</span>
            <el-button :disabled="!editable(key) || !dirty[key]" :loading="saving" @click="saveList(key)">保存名单</el-button>
          </div>
          <el-table :data="listRows(key)" empty-text="这份名单还是空的" class="mobile-cards access-table">
            <el-table-column label="Klei ID" min-width="220" class-name="access-id-column">
              <template #default="{ row }"><span class="mono">{{ row }}</span></template>
            </el-table-column>
            <el-table-column label="备注" min-width="160" class-name="access-note-column">
              <template #default="{ row }">{{ notes[row] || '—' }}</template>
            </el-table-column>
            <el-table-column v-if="auth.can('players.manage')" label="操作" width="100" align="right" class-name="access-action-column">
              <template #default="{ row }"><el-button link type="danger" :disabled="!editable(key)" @click="removeId(key, row)">移除</el-button></template>
            </el-table-column>
          </el-table>
          </template>
        </el-tab-pane>
      </el-tabs>
    </section>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'

import { useDraftGuard } from '../draft'

const saveStore = useSaveStore()
const auth = useAuthStore()
const online = ref([])
const selectedPlayer = ref(null)
const notes = ref({})
const loadingOnline = ref(false)
const activeList = ref('whitelist')
const listNames = { whitelist: '白名单', blocklist: '黑名单', adminlist: '游戏管理员' }
const lists = reactive({ whitelist: [], blocklist: [], adminlist: [] })
const dirty = reactive({ whitelist: false, blocklist: false, adminlist: false })
const newId = reactive({ whitelist: '', blocklist: '', adminlist: '' })
const saving = ref(false)
const meta = reactive({})
const listError = reactive({})
const pending = reactive({})
const onlineError = ref('')
const historyPlayers = ref([])
const historyQuery = ref('')
const historyLoading = ref(false)
const historyError = ref('')
let historyRequest = 0
let historyTimer = null
useDraftGuard(() => Object.values(dirty).some(Boolean), () => saving.value)
let timer = null
let onlineRequestPending = false

async function loadOnline(showLoading = false) {
  if (onlineRequestPending) return
  onlineRequestPending = true
  if (showLoading) loadingOnline.value = true
  try {
    const data = await api('/players/online')
    onlineError.value = ''
    online.value = data.players
    const onlineIds = new Set(online.value.map(player => player.userid))
    historyPlayers.value.forEach(player => { player.online = onlineIds.has(player.userid) })
    selectedPlayer.value = online.value.find(player => player.userid === selectedPlayer.value?.userid) || online.value[0] || null
  } catch (e) { onlineError.value = e.message } finally {
    onlineRequestPending = false
    loadingOnline.value = false
  }
}

async function loadNotes() {
  try { notes.value = (await api('/players/notes')).notes } catch { }
}

async function loadHistory() {
  const request = ++historyRequest
  historyLoading.value = true
  historyError.value = ''
  try {
    const data = await api(`/players/history?query=${encodeURIComponent(historyQuery.value.trim())}`)
    if (request !== historyRequest) return
    historyPlayers.value = data.players
    if (data.cluster !== saveStore.activeDir) {
      historyError.value = '开服存档已切换，正在重新加载历史玩家'
      await saveStore.refresh()
      loadHistory()
    }
  } catch (e) {
    if (request === historyRequest) historyError.value = e.message
  } finally {
    if (request === historyRequest) historyLoading.value = false
  }
}

function formatTime(timestamp) {
  return new Date(timestamp * 1000).toLocaleString('zh-CN')
}

function editable(key) {
  return auth.can('players.manage') && meta[key] && meta[key].cluster === saveStore.activeDir &&
    !pending[key] && !listError[key] && !saving.value
}

async function loadList(key) {
  if (pending[key] || saving.value) return
  pending[key] = true
  listError[key] = ''
  try {
    const data = await api(`/players/lists/${key}`)
    lists[key] = data.ids
    meta[key] = { cluster: data.cluster, revision: data.revision }
    dirty[key] = false
  } catch (e) {
    listError[key] = `${listNames[key]}读取失败，${e.message}`
  } finally {
    pending[key] = false
  }
}

async function retryList(key) {
  if (dirty[key]) {
    try {
      await ElMessageBox.confirm('重新加载后会丢失本页草稿。请先复制需要保留的 ID。', '重新加载名单', {
        type: 'warning', confirmButtonText: '放弃并重载', cancelButtonText: '取消',
      })
    } catch { return }
  }
  try {
    await saveStore.refresh()
    await loadList(key)
  } catch (e) { ElMessage.error(e.message) }
}

async function refreshPlayers() {
  try {
    await saveStore.refresh()
    onlineError.value = ''
    loadOnline(true)
    loadNotes()
    loadHistory()
    for (const key of Object.keys(listNames)) {
      if (!dirty[key]) loadList(key)
    }
  } catch (e) {
    onlineError.value = e.message
    for (const key of Object.keys(listNames)) {
      if (!meta[key]) listError[key] = '存档信息读取失败，请重试'
    }
  }
}

function listRows(key) { return lists[key] }

function addId(key) {
  if (!editable(key)) return
  const id = newId[key].trim()
  if (!id) return
  if (!id.startsWith('KU_')) ElMessage.warning('Klei ID 一般以 KU_ 开头，请确认')
  if (!lists[key].includes(id)) {
    lists[key].push(id)
    dirty[key] = true
  }
  newId[key] = ''
}

function removeId(key, id) {
  lists[key] = lists[key].filter(value => value !== id)
  dirty[key] = true
}

async function saveList(key) {
  if (!editable(key)) return
  saving.value = true
  try {
    const result = await api(`/players/lists/${key}`, { method: 'PUT', body: { ...meta[key], ids: lists[key] } })
    lists[key] = result.ids
    meta[key].revision = result.revision
    ElMessage.success(`${listNames[key]}已保存`)
    dirty[key] = false
  } catch (e) {
    if (e.status === 409) {
      listError[key] = e.message
      await saveStore.refresh().catch(() => {})
    }
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

function addToList(row, key) {
  if (!editable(key)) return
  activeList.value = key
  if (!lists[key].includes(row.userid)) {
    lists[key].push(row.userid)
    dirty[key] = true
    ElMessage.success(`已加入${listNames[key]}，请点击“保存名单”生效`)
  } else {
    ElMessage.info('该玩家已在名单中')
  }
}

function kickPlayer(row) {
  const target = saveStore.activeDir
  ElMessageBox.confirm(`确定将 ${row.name} 踢出服务器？`, '踢出玩家', { type: 'warning' })
    .then(async () => {
      try {
        await api('/players/kick', { method: 'POST', body: { userid: row.userid, cluster: target } })
        ElMessage.success('已踢出')
        setTimeout(loadOnline, 1500)
      } catch (e) { ElMessage.error(e.message) }
    }).catch(() => {})
}

function banPlayer(row) {
  const target = saveStore.activeDir
  ElMessageBox.confirm(`确定封禁 ${row.name}（${row.userid}）？封禁后无法进入服务器。`, '封禁玩家',
    { type: 'error', confirmButtonText: '封禁' })
    .then(async () => {
      try {
        await api('/players/ban', { method: 'POST', body: { userid: row.userid, cluster: target } })
        ElMessage.success('已封禁，并加入黑名单')
        if (!dirty.blocklist) {
          await loadList('blocklist')
        }
        setTimeout(loadOnline, 1500)
      } catch (e) { ElMessage.error(e.message) }
    }).catch(() => {})
}

function editNote(row) {
  ElMessageBox.prompt('为该玩家设置备注名', '玩家备注', {
    inputValue: notes.value[row.userid] || '', confirmButtonText: '保存', cancelButtonText: '取消',
  }).then(async ({ value }) => {
    try {
      await api('/players/notes', { method: 'PUT', body: { userid: row.userid, note: value || '' } })
      notes.value = { ...notes.value, [row.userid]: value }
      ElMessage.success('备注已保存')
    } catch (e) { ElMessage.error(e.message) }
  }).catch(() => {})
}

watch(historyQuery, () => {
  clearTimeout(historyTimer)
  historyTimer = setTimeout(loadHistory, 300)
})

onMounted(() => {
  refreshPlayers()
  window.addEventListener('focus', refreshPlayers)
  timer = setInterval(() => {
    if (!document.hidden) loadOnline()
  }, 15000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  clearTimeout(historyTimer)
  window.removeEventListener('focus', refreshPlayers)
})
</script>

<style scoped>
.list-error { display:flex; flex-wrap:wrap; gap:10px; align-items:center; color:var(--gold-bright); margin-bottom:12px; }
.online-count { display: flex; align-items: center; gap: 7px; color: var(--success); }
.online-count i { width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.players-layout { min-height: 280px; display: grid; grid-template-columns: minmax(300px, .9fr) minmax(0, 1.3fr); border: 1px solid var(--line-soft); }
.online-list { padding: 14px 12px; background: rgba(28, 19, 11, .44); border-right: 1px solid var(--line-soft); }
.online-list-title { padding: 5px 10px 13px; color: var(--gold); letter-spacing: 2px; }
.player-row {
  width: 100%; min-height: 62px; display: flex; align-items: center; gap: 11px; padding: 8px 10px;
  color: var(--text); background: transparent; border: 0; border-top: 1px solid var(--line-soft); cursor: pointer; text-align: left;
}
.player-row:hover { background: rgba(216, 175, 98, .07); }
.player-row.active { background: rgba(216, 175, 98, .12); box-shadow: 2px 0 var(--gold) inset; }
.player-avatar { width: 40px; height: 40px; flex-shrink: 0; overflow: hidden; border: 1px solid var(--line-soft); border-radius: 50%; background: #21170e; }
.player-avatar img { width: 100%; height: 100%; object-fit: contain; }
.player-row > span:nth-child(2) { flex: 1; min-width: 0; }
.player-row strong, .player-row small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.player-row strong { font-weight: 500; }
.player-row small { margin-top: 4px; color: var(--muted); font-size: 11px; }
.player-row em { color: var(--text-dim); font: normal 11px ui-monospace, monospace; }
.online-empty { padding: 32px 16px; color: var(--text-dim); text-align: center; }
.online-empty img { width: 65px; height: 80px; object-fit: contain; opacity: .5; }
.online-empty small { color: var(--muted); }
.player-detail { padding: 26px 32px; text-align: center; }
.player-portrait { width: 88px; height: 88px; margin: 0 auto 10px; overflow: hidden; border: 1px solid var(--line); border-radius: 50%; background: #21170e; }
.player-portrait img { width: 100%; height: 100%; object-fit: contain; }
.player-detail h2 { margin: 4px 0; color: var(--cream); font-size: 27px; font-weight: 500; overflow-wrap: anywhere; }
.player-note { color: var(--muted); }
.player-facts { max-width: 460px; margin: 18px auto; padding: 8px 18px; text-align: left; background: rgba(27, 19, 11, .38); border-top: 1px solid var(--line-soft); border-bottom: 1px solid var(--line-soft); }
.online-text { color: var(--success) !important; }
.player-actions { display: flex; justify-content: center; gap: 6px; flex-wrap: wrap; }
.history-panel, .access-panel { margin-top: 20px; padding: 18px 22px; background: rgba(29, 20, 12, .35); border: 1px solid var(--line-soft); }
.history-search { width: 260px; }
.history-id { display: block; margin-top: 3px; color: var(--muted); font-size: 11px; }
.access-toolbar { display: flex; align-items: center; gap: 9px; margin-bottom: 14px; }
.access-input { width: 300px; }
.unsaved-hint { color: var(--gold); font-size: 12px; }
@media (max-width: 760px) {
  .players-layout { grid-template-columns: 1fr; }
  .online-list { max-height: 300px; overflow-y: auto; border-right: 0; border-bottom: 1px solid var(--line-soft); }
  .player-detail { padding: 22px 14px; }
  .history-panel, .access-panel { padding: 14px 10px; }
  .history-search { width: 100%; }
  .history-table :deep(.el-table__row) { grid-template-columns: minmax(0, 1fr) auto; border-bottom: 1px solid var(--line-soft); }
  .history-table :deep(.history-name-column) { grid-column: 1; }
  .history-table :deep(.history-status-column) { grid-column: 2; }
  .history-table :deep(.history-first-column), .history-table :deep(.history-last-column),
  .history-table :deep(.history-actions-column) { grid-column: 1 / -1; }
  .history-table :deep(.history-first-column), .history-table :deep(.history-last-column) { color: var(--muted); font-size: 12px; }
  .history-table :deep(.history-actions-column .cell) { display: flex; gap: 5px; flex-wrap: wrap; }
  .history-table :deep(.history-actions-column .el-button) { margin: 0; }
  .access-toolbar { flex-wrap: wrap; }
  .access-toolbar .spacer { display: none; }
  .access-input { width: 100%; flex: 1 0 100%; }
  .access-toolbar > .el-button:last-child { margin-left: auto; }
  .unsaved-hint { flex: 1 0 100%; }
  .access-table :deep(.el-table__row) { grid-template-columns: minmax(0, 1fr) auto; border-bottom: 1px solid var(--line-soft); }
  .access-table :deep(.el-table__row:last-child) { border-bottom: 0; }
  .access-table :deep(.access-id-column) { grid-column: 1; grid-row: 1; }
  .access-table :deep(.access-note-column) { grid-column: 1; grid-row: 2; color: var(--muted); font-size: 13px; }
  .access-table :deep(.access-note-column .cell)::before { content: '备注：'; }
  .access-table :deep(.access-action-column) { grid-column: 2; grid-row: 1 / 3; align-self: center; }
  .access-table :deep(.access-id-column .mono) { overflow-wrap: anywhere; }
}
</style>
