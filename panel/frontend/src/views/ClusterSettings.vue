<template>
  <div class="page cluster-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">SERVER OPTIONS</div>
        <h1 class="page-title">服务器设置</h1>
      </div>
      <div class="page-actions page-actions--config">
        <SaveScopeSelect />
        <el-tag v-if="!auth.can('settings.edit')">只读模式</el-tag>
      </div>
    </div>

    <el-alert v-if="conflict" type="warning" :closable="false" title="服务器配置已变化，当前草稿仍保留。请核对后重新加载。">
      <el-button @click="reloadIni">放弃草稿并重载</el-button>
    </el-alert>
    <el-alert v-if="loadError" type="error" :closable="false" :title="loadError">
      <el-button @click="load">重新加载</el-button>
    </el-alert>
    <div v-else-if="!revision" v-loading="true" style="min-height:240px"></div>
    <div v-else class="server-settings-layout" v-loading="loading || saving || savingToken">
      <aside class="server-settings-nav">
        <button :class="{ active: activeSection === 'cluster' }" @click="activeSection = 'cluster'">
          <img src="/assets/dstui/icon_gears.png?v=4" alt="" /><span>集群配置<small>cluster.ini</small></span>
        </button>
        <button :class="{ active: activeSection === 'token' }" @click="activeSection = 'token'">
          <img src="/assets/dstui/icon_waxpaper.png?v=4" alt="" /><span>服务器凭证<small>Klei Token</small></span>
        </button>
        <button v-if="auth.can('server.update')" :class="{ active: activeSection === 'update' }" @click="activeSection = 'update'">
          <img src="/assets/dstui/icon_gears.png?v=4" alt="" /><span>游戏更新<small>STEAMCMD</small></span>
        </button>
        <button v-if="auth.can('settings.edit')" :class="{ active: activeSection === 'panel' }" @click="activeSection = 'panel'">
          <img src="/assets/dstui/icon_book_brimstone.png?v=4" alt="" /><span>面板设置<small>自动启动</small></span>
        </button>
        <div class="settings-nav-note">大部分配置会在服务器下次重启后生效。</div>
      </aside>

      <section v-if="activeSection === 'cluster'" class="server-settings-content">
        <div class="section-heading"><h2>集群配置</h2><small>CLUSTER.INI</small></div>
        <section class="direct-connect">
          <div class="direct-connect-heading">
            <strong>搜索不到服务器？</strong><span>通过森林分片直连</span>
          </div>
          <p>玩家进入游戏后按 <kbd>~</kbd> 打开控制台，粘贴连接代码并回车。</p>
          <div class="direct-connect-actions">
            <el-input v-model="connectionHost" class="connection-host" placeholder="服务器公网 IP 或域名" aria-label="直连服务器地址">
              <template #prepend>直连地址</template>
            </el-input>
            <el-button type="primary" :disabled="!connectionHost.trim()" @click="copyConnectionCode">
              <el-icon><CopyDocument /></el-icon>复制代码
            </el-button>
          </div>
          <code class="connection-code">{{ connectionCode }}</code>
          <p v-if="connectionHasPassword && auth.can('settings.edit')" class="connection-note">代码已包含当前保存的进服密码。</p>
          <p v-else-if="connectionHasPassword" class="connection-note">服务器设有进服密码；当前分组没有密码查看权限，复制的代码不包含密码。</p>
          <p class="connection-note">默认使用当前访问面板的地址；分享给公网玩家前请确认地址可从公网访问，并放行 UDP {{ connectionPort }} 端口。</p>
        </section>
        <el-form label-position="top" class="cluster-form">
          <div v-for="f in fields" :key="f.section + '.' + f.key" class="cluster-field">
            <el-form-item :label="f.label">
              <el-input v-if="f.type === 'str'" v-model="values[f.section + '.' + f.key]" :disabled="!auth.can('settings.edit')" />
              <el-input-number v-else-if="f.type === 'int'" v-model.number="values[f.section + '.' + f.key]"
                               :min="1" :max="64" :disabled="!auth.can('settings.edit')" />
              <CycleSelect v-else-if="f.type === 'bool'" :model-value="values[f.section + '.' + f.key]"
                           :options="[{ label: '启用', value: 'true' }, { label: '禁用', value: 'false' }]"
                           :disabled="!auth.can('settings.edit')" @update:model-value="v => values[f.section + '.' + f.key] = v" />
              <CycleSelect v-else-if="f.type.startsWith('select')" v-model="values[f.section + '.' + f.key]"
                           :options="f.type.slice(7).split(',').map(o => ({ label: gameModeName(o), value: o }))"
                           :disabled="!auth.can('settings.edit')" />
            </el-form-item>
          </div>
        </el-form>
        <div class="settings-save-bar">
          <span>更改将在重启服务器后生效</span>
          <el-button v-if="auth.can('settings.edit')" type="primary" :loading="saving" @click="saveIni">保存集群配置</el-button>
        </div>
      </section>

      <section v-else-if="activeSection === 'token'" class="server-settings-content">
        <div class="section-heading"><h2>Klei 服务器凭证</h2><small>AUTHENTICATION</small></div>
        <div class="token-layout">
          <div>
            <div class="token-status" :class="{ configured: hasToken }">
              <img src="/assets/dstui/icon_waxpaper.png?v=4" alt="" />
              <div><strong>{{ hasToken ? '凭证已配置' : '尚未配置凭证' }}</strong><span>{{ hasToken ? '服务器可以连接 Klei 服务' : '配置后服务器才能正式上线' }}</span></div>
            </div>
            <template v-if="auth.can('settings.edit')">
              <el-input v-model="token" type="textarea" :rows="4" placeholder="粘贴 pds-g^KU_... 格式的服务器 Token" class="token-input" />
              <el-button type="primary" :disabled="!token.trim()" :loading="savingToken" @click="saveToken">保存新凭证</el-button>
            </template>
          </div>
          <ol class="token-guide">
            <li>打开 <a href="https://accounts.klei.com/account/game/servers" target="_blank" rel="noopener">Klei 账户的游戏服务器页面</a></li>
            <li>选择 Don't Starve Together，添加新服务器</li>
            <li>复制生成的 Token 并粘贴到左侧</li>
          </ol>
        </div>
        <div v-if="auth.can('settings.edit')" class="credential-library">
          <div class="section-heading">
            <h2>凭证库</h2><small>跨存档快速取用</small>
            <el-button size="small" type="primary" @click="openCredentialDialog()">新增凭证</el-button>
          </div>
          <el-table :data="credentials" empty-text="还没有保存的凭证" class="credential-table mobile-cards">
            <el-table-column label="名称" min-width="140">
              <template #default="{ row }"><strong class="credential-name">{{ row.name }}</strong></template>
            </el-table-column>
            <el-table-column prop="preview" label="Token" min-width="170" />
            <el-table-column prop="note" label="备注" min-width="150" show-overflow-tooltip />
            <el-table-column label="最近使用" width="165">
              <template #default="{ row }">{{ row.last_used_at ? formatTime(row.last_used_at) : '尚未使用' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="210" align="right" class-name="credential-actions-column">
              <template #default="{ row }">
                <el-button size="small" type="primary" @click="applyCredential(row)">用于当前存档</el-button>
                <el-button size="small" text @click="openCredentialDialog(row)">编辑</el-button>
                <el-button size="small" text type="danger" @click="removeCredential(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </section>

      <section v-else-if="activeSection === 'panel'" class="server-settings-content">
        <div class="section-heading"><h2>面板设置</h2><small>AUTOMATION</small></div>
        <div class="panel-setting-row">
          <div><strong>面板启动时自动开服</strong><p>宿主机或面板服务重启后，自动拉起游戏分片。</p></div>
          <el-switch v-model="panelCfg.auto_start_shards" />
        </div>
        <div class="panel-setting-row">
          <div><strong>切换开服存档</strong><p>停服后，前往存档列表，在对应行点击“设为开服存档”。</p></div>
        </div>
        <div class="settings-save-bar"><span></span><el-button type="primary" :loading="savingPanel" @click="savePanel">保存面板设置</el-button></div>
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

    <el-dialog v-model="credentialDialog" :title="editingCredentialId ? '编辑凭证' : '新增凭证'" width="500px" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="saveCredential">
        <el-form-item label="凭证名称"><el-input v-model="credentialForm.name" maxlength="64" placeholder="例如：主服务器" /></el-form-item>
        <el-form-item v-if="!editingCredentialId" label="Klei Token">
          <el-input v-model="credentialForm.token" type="textarea" :rows="4" placeholder="粘贴 pds-g^KU_... 格式的服务器 Token" />
        </el-form-item>
        <el-form-item label="备注（可选）"><el-input v-model="credentialForm.note" maxlength="200" show-word-limit /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="credentialDialog = false">取消</el-button>
        <el-button type="primary" :loading="savingCredential" @click="saveCredential">保存到凭证库</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CopyDocument } from '@element-plus/icons-vue'
import { api } from '../api'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'
import CycleSelect from '../components/CycleSelect.vue'
import SaveScopeSelect from '../components/SaveScopeSelect.vue'

import { useDraftGuard } from '../draft'
import { useRoute } from 'vue-router'

const route = useRoute()
const revision = ref('')
const baseline = ref('')
const loadError = ref('')
const panelInitial = ref(false)
const auth = useAuthStore()
const saveStore = useSaveStore()
const fields = ref([])
const loading = ref(false)
const values = reactive({})
const hasToken = ref(false)
const token = ref('')
const saving = ref(false)
const savingToken = ref(false)
const savingPanel = ref(false)
const credentials = ref([])
const credentialDialog = ref(false)
const editingCredentialId = ref('')
const savingCredential = ref(false)
const credentialForm = reactive({ name: '', token: '', note: '' })
const activeSection = ref(route.query.section === 'token' ? 'token' : 'cluster')
const connectionHost = ref(window.location.hostname || '')
const connectionPort = ref(10999)
const connectionPassword = ref('')
const connectionHasPassword = ref(false)
const panelCfg = reactive({ auto_start_shards: false })
const gameVersion = ref({ running_shards: [] })
const checkingVersion = ref(false)
const updateState = reactive({ status: 'idle', attempt: 0, max_attempts: 3, message: '', log: [] })
const updateLogEl = ref(null)
let updatePoll = null

const connectionCode = computed(() => {
  const args = [JSON.stringify(connectionHost.value.trim()), connectionPort.value]
  if (connectionPassword.value) args.push(JSON.stringify(connectionPassword.value))
  return `c_connect(${args.join(', ')})`
})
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

function fallbackCopy(text) {
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  textarea.style.pointerEvents = 'none'
  document.body.appendChild(textarea)
  try {
    textarea.focus()
    textarea.select()
    return document.execCommand('copy')
  } finally {
    textarea.remove()
  }
}

async function copyConnectionCode() {
  if (!connectionHost.value.trim()) return ElMessage.warning('请输入服务器公网 IP 或域名')
  try {
    if (window.isSecureContext && navigator.clipboard) {
      await navigator.clipboard.writeText(connectionCode.value)
    } else if (!fallbackCopy(connectionCode.value)) {
      throw new Error('copy failed')
    }
    ElMessage.success('连接代码已复制，可发送给玩家')
  } catch {
    ElMessage.error('复制失败，请手动选中连接代码复制')
  }
}

function gameModeName(mode) {
  return { survival: '生存', relaxed: '轻松', wilderness: '荒野', lightsout: '暗无天日', endless: '无尽' }[mode] || mode
}

function formSnapshot() {
  return JSON.stringify(Object.entries(values).map(([key, value]) => [key, String(value)]))
}
const conflict = ref(false)
async function reloadIni() { if (await allowChange()) load() }
const allowChange = useDraftGuard(() => revision.value && (baseline.value !== formSnapshot() ||
  token.value.trim() || panelCfg.auto_start_shards !== panelInitial.value),
  () => saving.value || savingToken.value || savingPanel.value)

let loadVersion = 0

async function load() {
  const version = ++loadVersion
  conflict.value = false
  revision.value = ''
  loadError.value = ''
  fields.value = []
  for (const key of Object.keys(values)) delete values[key]
  token.value = ''
  loading.value = true
  try {
    if (!saveStore.loaded) await saveStore.refresh()
    const dir = saveStore.working
    if (!dir) throw new Error('没有可编辑的存档')
    const data = await api(`/cluster/ini?cluster=${encodeURIComponent(dir)}`)
    if (version !== loadVersion || dir !== saveStore.working) return
    fields.value = data.fields
    hasToken.value = data.has_token
    connectionPort.value = data.server_port ?? 10999
    connectionPassword.value = data.connection_password || ''
    connectionHasPassword.value = !!data.has_password
    token.value = ''
    for (const field of data.fields) values[field.section + '.' + field.key] = field.value
    if (auth.can('settings.edit')) {
      const [panelResult] = await Promise.all([api('/cluster/panel'), loadCredentials()])
      if (version !== loadVersion) return
      panelCfg.auto_start_shards = panelResult.config.auto_start_shards
      panelInitial.value = panelCfg.auto_start_shards
    }
    baseline.value = formSnapshot()
    revision.value = data.revision
  } catch (e) {
    if (version === loadVersion) loadError.value = '无法打开存档设置，' + e.message
  } finally {
    if (version === loadVersion) loading.value = false
  }
}

async function saveIni() {
  if (!revision.value || loading.value || saving.value) return
  saving.value = true
  try {
    const result = await api('/cluster/ini', { method: 'PUT', body: { values: { ...values }, cluster: saveStore.working, revision: revision.value } })
    revision.value = result.revision
    for (const key of Object.keys(values)) {
      if (typeof values[key] === 'string') values[key] = values[key].trim()
    }
    baseline.value = formSnapshot()
    await saveStore.refresh().catch(() => ElMessage.warning('配置已保存，存档名称刷新失败'))
    connectionPassword.value = values['NETWORK.cluster_password'] || ''
    connectionHasPassword.value = !!connectionPassword.value
    ElMessage.success(result.message)
  } catch (e) {
    if (e.status === 409) conflict.value = true
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

async function saveToken() {
  savingToken.value = true
  try {
    await api('/cluster/token', { method: 'PUT', body: { token: token.value.trim(), cluster: saveStore.working } })
    ElMessage.success('Token 已保存')
    token.value = ''
    hasToken.value = true
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingToken.value = false
  }
}

async function loadCredentials() {
  if (!auth.can('settings.edit')) return
  credentials.value = (await api('/credentials')).credentials
}

function openCredentialDialog(row = null) {
  editingCredentialId.value = row?.id || ''
  credentialForm.name = row?.name || ''
  credentialForm.token = ''
  credentialForm.note = row?.note || ''
  credentialDialog.value = true
}

async function saveCredential() {
  if (!credentialForm.name.trim()) return ElMessage.warning('请输入凭证名称')
  if (!editingCredentialId.value && !credentialForm.token.trim()) return ElMessage.warning('请输入 Klei Token')
  savingCredential.value = true
  try {
    const body = { name: credentialForm.name.trim(), note: credentialForm.note.trim() }
    if (editingCredentialId.value) {
      await api(`/credentials/${editingCredentialId.value}`, { method: 'PUT', body })
    } else {
      await api('/credentials', { method: 'POST', body: { ...body, token: credentialForm.token.trim() } })
    }
    credentialDialog.value = false
    await loadCredentials()
    ElMessage.success('凭证已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingCredential.value = false
  }
}

async function applyCredential(row) {
  try {
    await api(`/credentials/${row.id}/apply`, {
      method: 'POST', body: { cluster: saveStore.working },
    })
    hasToken.value = true
    await loadCredentials()
    ElMessage.success(saveStore.isWorkingActive ? `已应用「${row.name}」，重启后生效` : `已应用「${row.name}」`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function removeCredential(row) {
  try {
    await ElMessageBox.confirm(`确定从凭证库删除「${row.name}」？已应用到存档的 Token 会继续保留。`, '删除凭证', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
    await api(`/credentials/${row.id}`, { method: 'DELETE' })
    await loadCredentials()
    ElMessage.success('凭证已删除')
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message)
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
  load()
  if (auth.can('server.update')) loadGameVersion()
})
onBeforeUnmount(() => clearInterval(updatePoll))
watch(() => saveStore.working, () => {
  if (saveStore.loaded) load()
}, { flush: 'sync' })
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
.settings-nav-note { padding: 22px 12px; color: var(--muted); font-size: 12px; line-height: 1.7; }
.server-settings-content { min-width: 0; padding: 24px 28px; }
.direct-connect { margin-bottom: 24px; padding: 16px 18px; background: rgba(24, 17, 10, .42); border: 1px solid var(--line-soft); }
.direct-connect-heading { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.direct-connect-heading strong { color: var(--cream); font-size: 16px; font-weight: 500; }
.direct-connect-heading span { color: var(--muted); font-size: 12px; }
.direct-connect p { margin: 6px 0 14px; color: var(--text-dim); font-size: 13px; }
.direct-connect kbd { padding: 1px 5px; color: var(--gold-bright); background: var(--panel-deep); border: 1px solid var(--line); font-family: inherit; }
.direct-connect-actions { display: flex; align-items: center; gap: 10px; }
.connection-host { flex: 1; max-width: 480px; }
.direct-connect-actions .el-button { flex-shrink: 0; }
.direct-connect-actions .el-icon { margin-right: 6px; }
.connection-code { display: block; margin-top: 12px; padding: 10px 13px; overflow-x: auto; color: var(--gold-bright); background: #17110b; border: 1px solid var(--line-soft); font: 13px/1.5 ui-monospace, monospace; white-space: nowrap; user-select: all; }
.direct-connect .connection-note { margin: 9px 0 0; color: var(--muted); font-size: 12px; line-height: 1.6; }
.cluster-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 28px; max-width: 940px; }
.cluster-field :deep(.el-form-item) { margin-bottom: 19px; }
.cluster-field :deep(.el-input), .cluster-field :deep(.el-input-number) { width: 100%; }
.cluster-field :deep(.cycle-select) { width: 100%; }
.settings-save-bar { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--line-soft); }
.settings-save-bar > span { color: var(--muted); font-size: 12px; }
.token-layout { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(230px, .8fr); gap: 28px; }
.token-status { display: flex; align-items: center; gap: 14px; margin-bottom: 20px; padding: 16px; color: var(--danger); background: rgba(63, 30, 21, .35); border: 1px solid var(--line-soft); }
.token-status.configured { color: var(--success); background: rgba(43, 61, 30, .28); }
.token-status img { width: 45px; height: 45px; object-fit: contain; }
.token-status strong, .token-status span { display: block; }
.token-status strong { font-size: 18px; }
.token-status span { margin-top: 4px; color: var(--text-dim); font-size: 12px; }
.token-input { margin-bottom: 14px; }
.token-guide { margin: 0; padding: 18px 18px 18px 38px; color: var(--text-dim); background: rgba(27, 19, 11, .38); line-height: 2; }
.token-guide li { padding-left: 5px; margin-bottom: 8px; }
.credential-library { margin-top: 28px; padding-top: 22px; border-top: 1px solid var(--line-soft); }
.credential-library .section-heading { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.credential-library .section-heading .el-button { margin-left: auto; }
.credential-name { color: var(--cream); font-weight: 500; }
.credential-table { width: 100%; }
.panel-setting-row { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 20px 0; border-bottom: 1px solid var(--line-soft); }
.panel-setting-row strong { color: var(--cream); font-size: 17px; font-weight: 500; }
.panel-setting-row p { margin: 6px 0 0; color: var(--muted); line-height: 1.6; }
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
  .cluster-form, .token-layout { grid-template-columns: 1fr; }
  .server-settings-content { padding: 20px; }
}
@media (max-width: 640px) {
  .server-settings-layout { display: block; }
  .server-settings-nav { display: flex; overflow-x: auto; padding: 7px; border-right: 0; border-bottom: 1px solid var(--line-soft); }
  .server-settings-nav button { width: auto; min-width: 154px; flex-shrink: 0; gap: 10px; border-bottom: 0; }
  .server-settings-nav button span { white-space: nowrap; }
  .settings-nav-note { display: none; }
  .server-settings-content { padding: 18px 12px; }
  .direct-connect { padding: 14px 12px; }
  .direct-connect-actions { align-items: stretch; flex-direction: column; }
  .connection-host { width: 100%; max-width: none; }
  .settings-save-bar { align-items: flex-start; flex-direction: column; }
  .credential-table :deep(.el-table__row) { grid-template-columns: minmax(0, 1fr); border-bottom: 1px solid var(--line-soft); }
  .credential-table :deep(.el-table__row:last-child) { border-bottom: 0; }
  .credential-table :deep(.credential-actions-column) { padding-top: 8px; }
  .credential-table :deep(.credential-actions-column .cell) { display: flex; gap: 5px; flex-wrap: wrap; }
  .credential-table :deep(.credential-actions-column .el-button) { margin: 0; }
  .game-version-grid { grid-template-columns: 1fr; }
  .game-update-actions, .game-update-message { align-items: flex-start; flex-direction: column; }
}
</style>
