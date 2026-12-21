<template>
  <div class="page console-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">REMOTE LUA CONSOLE</div>
        <h1 class="page-title">控制台</h1>
        <div class="page-desc">当前开服：{{ saveStore.activeName }}</div>
      </div>
      <div class="page-actions">
        <el-radio-group v-model="shard">
          <el-radio-button value="Master">森林</el-radio-button>
          <el-radio-button value="Caves">洞穴</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div class="console-layout">
      <section class="terminal-panel">
        <div class="terminal-heading">
          <span><i :class="{ online: running[shard] }"></i> {{ shard === 'Master' ? '森林世界' : '洞穴世界' }} · Lua 终端 · {{ running[shard] == null ? '状态未知' : running[shard] ? '运行中' : '已停止' }}</span>
          <el-button size="small" text @click="entries = []">清空记录</el-button>
        </div>
        <div class="console-output" ref="outEl">
          <div class="console-welcome">Don't Starve Together dedicated server console<br />输入 Lua 指令，或使用下方快捷操作。按 ↑ / ↓ 翻阅历史。<br /></div>
          <div v-for="(entry, i) in visibleEntries" :key="i" class="console-entry">
            <div><span class="time">[{{ entry.time }} · {{ entry.cluster }} · {{ entry.scope }}]</span> <span class="cmd">&gt; {{ entry.cmd }}</span></div>
            <div v-if="entry.out">{{ entry.out }}</div>
            <div v-if="entry.err" class="err">{{ entry.err }}</div>
          </div>
          <div v-if="sending" class="console-running">正在等待世界回应…</div>
        </div>
        <div class="command-line">
          <span class="command-prompt">lua &gt;</span>
          <el-input v-model="command" class="mono" placeholder="例如 c_announce(&quot;hello&quot;)，回车执行"
                    @keyup.enter="exec" @keyup.up="historyPrev" @keyup.down="historyNext" />
          <el-button type="primary" :loading="sending" @click="exec">执行</el-button>
        </div>
      </section>

      <section class="custom-panel">
        <div class="section-heading">
          <h2>我的快捷按钮</h2><small>CUSTOM</small>
          <div class="spacer" />
          <el-button size="small" type="primary" :disabled="shortcuts.length >= 30" @click="openShortcut()">新建快捷按钮</el-button>
        </div>
        <p class="custom-note">保存在当前账号下，仅你可见。点击按钮会在当前选择的{{ shard === 'Master' ? '森林' : '洞穴' }}分片执行。</p>
        <div v-if="shortcuts.length" class="custom-grid">
          <div v-for="shortcut in shortcuts" :key="shortcut.id" class="custom-item">
            <el-button class="custom-run" :title="shortcut.command" :disabled="sending" @click="runShortcut(shortcut)">
              {{ shortcut.name }}
            </el-button>
            <div class="custom-item-actions">
              <el-button size="small" text @click="openShortcut(shortcut)">编辑</el-button>
              <el-button size="small" text type="danger" @click="removeShortcut(shortcut)">删除</el-button>
            </div>
          </div>
        </div>
        <div v-else class="custom-empty">还没有自定义按钮。把常用的 Lua 指令保存下来，下次一键执行。</div>
      </section>

      <section class="preset-panel">
        <div class="section-heading"><h2>快捷操作</h2><small>PRESETS</small></div>
        <div class="preset-groups">
          <section v-for="group in presetGroups" :key="group.id" class="preset-group">
            <div class="preset-group-heading">
              <h3>{{ group.title }}</h3><small>{{ group.description }}</small>
            </div>
            <div class="preset-buttons">
              <el-button v-for="p in group.items" :key="p.id" class="preset-button"
                         :type="p.danger ? 'danger' : 'default'" :title="p.name" @click="runPreset(p)">
                {{ presetName(p) }}
              </el-button>
            </div>
          </section>
        </div>
      </section>
    </div>

    <el-dialog v-model="paramDialog" :title="activePreset?.name" width="440px">
      <el-form label-position="top">
        <el-form-item v-for="p in activePreset?.params || []" :key="p.key" :label="p.label">
          <el-select v-if="p.type === 'select' || p.type === 'player'" v-model="paramValues[p.key]"
                     :filterable="p.type === 'player'" style="width: 100%">
            <el-option v-for="o in paramOptions(p)" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <el-input-number v-else-if="p.type === 'number'" v-model="paramValues[p.key]" :min="p.min ?? 1" :max="p.max ?? 999" />
          <el-input v-else v-model="paramValues[p.key]" />
        </el-form-item>
      </el-form>
      <div v-if="activePreset?.id === 'rollback'" class="preset-dialog-note">
        回档按自动存档快照计算，通常一天一个。0 天仅重载最近存档，不回退历史；1–5 天回退对应数量的快照。森林与洞穴将一起处理。
      </div>
      <template #footer>
        <el-button @click="paramDialog = false">取消</el-button>
        <el-button type="primary" @click="confirmPreset">执行指令</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="shortcutDialog" :title="editingShortcutId ? '编辑快捷按钮' : '新建快捷按钮'"
               width="520px" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="saveShortcut">
        <el-form-item label="按钮名称">
          <el-input v-model="shortcutForm.name" maxlength="30" show-word-limit placeholder="例如：保存并公告" autofocus />
        </el-form-item>
        <el-form-item label="Lua 指令">
          <el-input v-model="shortcutForm.command" type="textarea" :rows="5" class="mono"
                    maxlength="2000" show-word-limit placeholder="例如：c_announce(&quot;服务器即将重启&quot;)" />
        </el-form-item>
      </el-form>
      <div class="shortcut-dialog-note">按钮仅保存指令，不会自动执行。之后点击按钮时，会在当前选择的分片运行。</div>
      <template #footer>
        <el-button @click="shortcutDialog = false">取消</el-button>
        <el-button type="primary" :loading="shortcutSaving" @click="saveShortcut">{{ editingShortcutId ? '保存修改' : '生成按钮' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useSaveStore } from '../saveStore'

const saveStore = useSaveStore()
const shard = ref('Master')
const presets = ref([])
const entries = ref([])
const running = ref({})
const visibleEntries = computed(() => entries.value.filter(entry =>
  entry.cluster === saveStore.activeDir && (!entry.shard || entry.shard === shard.value)))
let statusTimer
async function refreshStatus() {
  try {
    const result = await api('/console/status')
    if (saveStore.activeDir !== result.cluster) await saveStore.refresh()
    running.value = result.running
  } catch { running.value = {} }
}

function receipt(all = false) {
  return { cluster: saveStore.activeDir, shard: all ? null : shard.value,
    scope: all ? '森林与洞穴' : shard.value === 'Master' ? '森林' : '洞穴', time: now() }
}
const command = ref('')
const sending = ref(false)
const outEl = ref(null)
const paramDialog = ref(false)
const activePreset = ref(null)
const paramValues = reactive({})
const history = ref([])
const onlinePlayers = ref([])
const shortcuts = ref([])
const shortcutDialog = ref(false)
const shortcutSaving = ref(false)
const editingShortcutId = ref(null)
const shortcutForm = reactive({ name: '', command: '' })
let historyIdx = -1

const presetGroups = computed(() => [
  { id: 'server', title: '服务器管理', description: '保存、公告与诊断', ids: ['save', 'announce', 'players', 'mem'] },
  { id: 'assist', title: '远程协助', description: '玩家救援与物品发放，作用于所选分片', ids: ['spawn', 'revive', 'restore', 'respawn', 'teleport'] },
  { id: 'archive', title: '存档管理', description: '回档会同步处理森林与洞穴', ids: ['shutdown_save', 'rollback'] },
].map(group => ({
  ...group,
  items: group.ids.map(id => presets.value.find(preset => preset.id === id)).filter(Boolean),
})))

const shortNames = {
  shutdown_save: '保存并关闭', rollback: '回档（n 天）',
  spawn: '发放物品', revive: '复活玩家', restore: '恢复状态', respawn: '返回出生点',
  teleport: '传送至玩家', players: '在线玩家', mem: 'Lua 内存',
}

function presetName(preset) {
  return shortNames[preset.id] || preset.name
}

function paramOptions(param) {
  if (param.type === 'player') {
    return onlinePlayers.value.map(player => ({ value: player.userid, label: `${player.name} · ${player.userid}` }))
  }
  return (param.options || []).map(option => (
    typeof option === 'object' ? option : { value: option, label: option }
  ))
}

function now() {
  return new Date().toLocaleTimeString('zh-CN', { hour12: false })
}

async function scrollBottom() {
  await nextTick()
  if (outEl.value) outEl.value.scrollTop = outEl.value.scrollHeight
}

function pushEntry(entry) {
  entries.value.push(entry)
  if (entries.value.length > 300) entries.value.splice(0, entries.value.length - 300)
  scrollBottom()
}

async function send(cmd, label = '') {
  const context = receipt()
  sending.value = true
  try {
    const { output } = await api('/console/exec', { method: 'POST', body: { cluster: context.cluster, shard: shard.value, command: cmd } })
    pushEntry({ ...context, cmd: label ? `${label} → ${cmd}` : cmd, out: output })
  } catch (e) {
    pushEntry({ ...context, cmd: label ? `${label} → ${cmd}` : cmd, err: e.message })
  } finally {
    sending.value = false
  }
}

async function exec() {
  const cmd = command.value.trim()
  if (!cmd || sending.value) return
  history.value.push(cmd)
  historyIdx = history.value.length
  command.value = ''
  await send(cmd)
}

function historyPrev() {
  if (historyIdx > 0) { historyIdx--; command.value = history.value[historyIdx] || '' }
}
function historyNext() {
  if (historyIdx < history.value.length - 1) { historyIdx++; command.value = history.value[historyIdx] }
  else { historyIdx = history.value.length; command.value = '' }
}

function confirmAndRun(preset, params) {
  let message = `确定执行「${preset.name}」？`
  if (preset.id === 'rollback') {
    const days = Number(params.days ?? 1)
    message = days === 0
      ? '将重载森林和洞穴的最近存档，丢弃尚未保存的进度，但不回退历史快照。确定继续？'
      : `将森林和洞穴一起回退 ${days} 个自动存档快照（通常相当于 ${days} 天）。确定继续？`
  }
  ElMessageBox.confirm(message, '存档管理',
    { type: 'warning', confirmButtonText: '执行', cancelButtonText: '取消' })
    .then(() => doPreset(preset, params)).catch(() => {})
}

async function runPreset(preset) {
  if (preset.params?.some(param => param.type === 'player')) {
    try {
      const data = await api('/players/online')
      onlinePlayers.value = data.players
    } catch (e) {
      ElMessage.error(e.message)
      return
    }
  }
  if (preset.params?.length) {
    activePreset.value = preset
    for (const param of preset.params) {
      paramValues[param.key] = param.default ?? (param.type === 'player' ? onlinePlayers.value[0]?.userid || '' : param.type === 'number' ? 1 : '')
    }
    paramDialog.value = true
    return
  }
  if (preset.danger) {
    confirmAndRun(preset, {})
  } else {
    doPreset(preset, {})
  }
}

function confirmPreset() {
  const missing = activePreset.value?.params?.find(param => !String(paramValues[param.key] ?? '').trim())
  if (missing) return ElMessage.warning(`请填写${missing.label}`)
  paramDialog.value = false
  const preset = activePreset.value
  const params = { ...paramValues }
  if (preset.danger) {
    confirmAndRun(preset, params)
  } else {
    doPreset(preset, params)
  }
}

async function doPreset(preset, params) {
  const context = receipt(preset.all_shards)
  if (sending.value) return
  sending.value = true
  try {
    const { output, command: cmd } = await api('/console/preset', {
      method: 'POST', body: { cluster: context.cluster, shard: shard.value, preset_id: preset.id, params },
    })
    pushEntry({ ...context, cmd: `${preset.name} → ${cmd}`, out: output })
  } catch (e) {
    pushEntry({ ...context, cmd: preset.name, err: e.message })
  } finally {
    sending.value = false
  }
}

function runShortcut(shortcut) {
  if (!sending.value) send(shortcut.command, shortcut.name)
}

function openShortcut(shortcut = null) {
  editingShortcutId.value = shortcut?.id || null
  shortcutForm.name = shortcut?.name || ''
  shortcutForm.command = shortcut?.command || ''
  shortcutDialog.value = true
}

async function saveShortcut() {
  const name = shortcutForm.name.trim()
  const command = shortcutForm.command.trim()
  if (!name || !command) return ElMessage.warning('请填写按钮名称和 Lua 指令')
  shortcutSaving.value = true
  try {
    const id = editingShortcutId.value
    const result = await api(id ? `/console/shortcuts/${id}` : '/console/shortcuts', {
      method: id ? 'PUT' : 'POST', body: { name, command },
    })
    if (id) {
      const index = shortcuts.value.findIndex(shortcut => shortcut.id === id)
      if (index >= 0) shortcuts.value[index] = result.shortcut
    } else {
      shortcuts.value.push(result.shortcut)
    }
    shortcutDialog.value = false
    ElMessage.success(id ? '快捷按钮已更新' : '快捷按钮已生成')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    shortcutSaving.value = false
  }
}

function removeShortcut(shortcut) {
  ElMessageBox.confirm(`确定删除快捷按钮「${shortcut.name}」？只会删除按钮，不会执行其中的指令。`, '删除快捷按钮',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    .then(async () => {
      try {
        await api(`/console/shortcuts/${shortcut.id}`, { method: 'DELETE' })
        shortcuts.value = shortcuts.value.filter(row => row.id !== shortcut.id)
        ElMessage.success('快捷按钮已删除')
      } catch (e) {
        ElMessage.error(e.message)
      }
    }).catch(() => {})
}

onBeforeUnmount(() => clearInterval(statusTimer))
onMounted(async () => {
  refreshStatus()
  statusTimer = setInterval(() => { if (!document.hidden) refreshStatus() }, 15000)
  try {
    const [presetData, shortcutData, playerData] = await Promise.all([
      api('/console/presets'), api('/console/shortcuts'), api('/players/online').catch(() => ({ players: [] })),
    ])
    presets.value = presetData.presets
    shortcuts.value = shortcutData.shortcuts
    onlinePlayers.value = playerData.players
  } catch (e) {
    ElMessage.error(e.message)
  }
})
</script>

<style scoped>
.console-layout { display: flex; flex-direction: column; gap: 20px; }
.terminal-panel { min-width: 0; }
.terminal-heading { display: flex; align-items: center; justify-content: space-between; padding: 0 2px 10px; color: var(--text-dim); }
.terminal-heading i { display: inline-block; width: 7px; height: 7px; margin-right: 7px; border-radius: 50%; background: var(--muted); }
.terminal-heading i.online { background:var(--success); box-shadow:0 0 7px var(--success); }
.console-output { height: 390px; }
.console-welcome { margin-bottom: 18px; color: #897657; line-height: 1.7; }
.console-entry { margin-bottom: 13px; line-height: 1.55; }
.console-running { color: var(--gold); }
.command-line { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.command-prompt { color: var(--gold); font: 15px ui-monospace, monospace; white-space: nowrap; }
.command-line .el-input { flex: 1; }
.custom-panel, .preset-panel { padding: 18px; background: rgba(29, 20, 12, .4); border: 1px solid var(--line-soft); }
.custom-note { margin: -4px 0 14px; color: var(--muted); font-size: 12px; line-height: 1.6; }
.custom-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.custom-item { min-width: 0; padding: 8px; background: rgba(25, 17, 10, .32); border: 1px solid var(--line-soft); }
.custom-run.el-button { width: 100%; margin: 0; padding-inline: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.console-page :deep(.el-button:not(.is-text):not(.is-link) > span) {
  width: 100%;
  min-height: 20px;
  position: relative;
  top: -1px;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
}
.custom-run.el-button :deep(span) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.custom-item-actions { display: flex; justify-content: flex-end; gap: 6px; }
.custom-item-actions .el-button { margin: 0; }
.custom-empty { padding: 20px; color: var(--muted); border: 1px dashed var(--line-soft); line-height: 1.7; text-align: center; }
.shortcut-dialog-note { color: var(--text-dim); font-size: 13px; line-height: 1.7; }
.preset-groups { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.preset-group { min-width: 0; padding: 14px; background: rgba(25, 17, 10, .32); border: 1px solid var(--line-soft); }
.preset-group-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin-bottom: 13px; }
.preset-group-heading h3 { margin: 0; color: var(--cream); font-size: 16px; font-weight: 500; letter-spacing: 1px; }
.preset-group-heading small { color: var(--muted); font-size: 12px; line-height: 1.5; }
.preset-dialog-note { margin-top: 14px; color: var(--text-dim); font-size: 13px; line-height: 1.7; }
.preset-buttons { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px 7px; }
.preset-button.el-button { width: 100%; min-height: 40px; margin: 0; padding: 7px 10px; white-space: normal; line-height: 1.3; }
@media (max-width: 1050px) {
  .custom-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .preset-groups { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .preset-group:last-child { grid-column: 1 / -1; }
}
@media (max-width: 640px) {
  .custom-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .preset-groups { grid-template-columns: 1fr; }
  .preset-group:last-child { grid-column: auto; }
  .custom-panel, .preset-panel { padding: 12px; }
  .preset-group-heading { align-items: flex-start; flex-direction: column; gap: 4px; }
}
@media (max-width: 560px) {
  .command-line { flex-wrap: wrap; }
  .command-prompt { display: none; }
  .command-line .el-input { flex-basis: 100%; }
  .command-line .el-button { width: 100%; }
  .console-output { height: 42vh; min-height: 280px; }
}
</style>
