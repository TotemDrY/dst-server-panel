<template>
  <section v-if="saveStore.loaded && !dismissed" class="setup-wizard">
    <div class="setup-heading">
      <div>
        <div class="page-eyebrow">FIRST RUN</div>
        <h2>首次部署向导</h2>
        <p>按顺序完成四个步骤，即可创建并启动第一个饥荒联机版世界。</p>
      </div>
      <el-button text @click="dismissed = true">稍后再说</el-button>
    </div>

    <div class="setup-steps">
      <div v-for="(label, index) in ['安装服务端', '创建空存档', '配置凭证', '启动世界']" :key="label"
           class="setup-step" :class="{ active: activeStep === index, done: stepDone(index) }">
        <span>{{ stepDone(index) ? '✓' : index + 1 }}</span><strong>{{ label }}</strong>
      </div>
    </div>

    <div v-if="activeStep === 0" class="setup-content">
      <h3>安装 SteamCMD 与游戏服务端</h3>
      <p>无需预先安装 SteamCMD 或饥荒。面板会自动下载 SteamCMD，再安装 DST 森林与洞穴共用的服务端文件。</p>
      <p class="setup-note">下载量约 4GB，请保持面板服务运行。安装期间不能启动游戏。</p>
      <el-button v-if="auth.can('server.update')" type="primary" :loading="startingInstall"
                 :disabled="installRunning" @click="install">
        {{ installRunning ? '正在安装' : '下载并安装服务端' }}
      </el-button>
      <el-alert v-else type="info" :closable="false" title="当前账号没有安装权限，请联系服主完成游戏安装。" />
    </div>

    <div v-else-if="activeStep === 1" class="setup-content">
      <h3>创建第一个空存档</h3>
      <p>先设置基础信息，森林与洞穴会在首次启动时生成。创建过程不会立即开服。</p>
      <template v-if="canCreate">
        <el-form label-position="top" class="create-save-form" @submit.prevent="createSave">
          <el-form-item label="存档与服务器名称" required>
            <el-input v-model="createForm.name" maxlength="64" placeholder="例如：我们的长期世界" autofocus />
          </el-form-item>
          <el-form-item label="进服密码（留空为公开）">
            <el-input v-model="createForm.password" type="password" show-password maxlength="64" />
          </el-form-item>
          <el-form-item label="最大玩家数">
            <el-input-number v-model="createForm.max_players" :min="1" :max="64" />
          </el-form-item>
          <el-form-item label="游戏模式">
            <el-select v-model="createForm.game_mode">
              <el-option label="生存" value="survival" />
              <el-option label="轻松" value="relaxed" />
              <el-option label="荒野" value="wilderness" />
              <el-option label="暗无天日" value="lightsout" />
            </el-select>
          </el-form-item>
        </el-form>
        <el-button type="primary" :disabled="!createForm.name.trim()" :loading="creating" @click="createSave">创建并继续</el-button>
      </template>
      <el-alert v-else type="info" :closable="false" title="创建存档需要存档管理、切换开服和服务器设置权限，请联系服主操作。" />
    </div>

    <div v-else-if="activeStep === 2" class="setup-content">
      <h3>配置 Klei 服务器 Token</h3>
      <p>打开 <a href="https://accounts.klei.com/account/game/servers" target="_blank" rel="noopener">Klei 游戏服务器页面</a>，添加 Don't Starve Together 服务器并复制 Token。</p>
      <template v-if="auth.can('settings.edit')">
        <el-input v-model="token" type="textarea" :rows="4" placeholder="粘贴 pds-g^KU_... 格式的服务器 Token" />
        <el-button type="primary" :disabled="!token.trim()" :loading="savingToken" @click="saveToken">保存并继续</el-button>
      </template>
      <el-alert v-else type="info" :closable="false" title="当前账号没有凭证配置权限，请联系服主完成设置。" />
    </div>

    <div v-else class="setup-content">
      <h3>一切就绪，可以生成并启动世界</h3>
      <p>将启动当前存档「{{ targetName }}」的森林与洞穴分片。首次生成世界可能需要几分钟。</p>
      <el-button v-if="auth.can('server.control')" type="primary" size="large" :loading="startingServer"
                 :disabled="operationRunning" @click="startServer">生成并启动森林与洞穴</el-button>
      <el-alert v-else type="success" :closable="false" title="部署已完成，具有开服权限的账号现在可以启动世界。" />
    </div>

    <div v-if="installRunning || updateState.status === 'failed'" class="setup-progress">
      <div class="setup-progress-heading">
        <strong :class="updateState.status">{{ updateState.message }}</strong>
        <span v-if="installRunning">第 {{ updateState.attempt }}/{{ updateState.max_attempts }} 次尝试</span>
      </div>
      <pre class="setup-log">{{ updateLog }}</pre>
      <el-button v-if="updateState.status === 'failed' && auth.can('server.update')"
                 type="primary" @click="install">重试安装</el-button>
    </div>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { useAuthStore } from '../store'
import { useServerStore } from '../serverStore'
import { useSaveStore } from '../saveStore'

const props = defineProps({ status: { type: Object, required: true } })
const emit = defineEmits(['refresh'])
const auth = useAuthStore()
const serverStore = useServerStore()
const saveStore = useSaveStore()
const token = ref('')
const savingToken = ref(false)
const startingInstall = ref(false)
const startingServer = ref(false)
const creating = ref(false)
const engaged = ref(false)
const dismissed = ref(false)
const createForm = reactive({ name: '', password: '', max_players: 6, game_mode: 'survival' })
const updateState = reactive({ status: 'idle', attempt: 0, max_attempts: 3, message: '', log: [] })
let pollTimer = null

const installRunning = computed(() => updateState.status === 'running')
const operationRunning = computed(() => serverStore.job?.status === 'running')
const hasSave = computed(() => saveStore.clusters.length > 0)
const canCreate = computed(() => auth.can('saves.manage') && auth.can('saves.activate') && auth.can('settings.edit'))
const targetCluster = computed(() => saveStore.activeDir || props.status.cluster_name)
const targetName = computed(() => saveStore.activeName || targetCluster.value)
const activeStep = computed(() => {
  if (!props.status.game_installed || installRunning.value) return 0
  if (!hasSave.value) return 1
  if (!props.status.has_token) return 2
  return 3
})
const updateLog = computed(() => updateState.log.join('\n') || '正在准备安装任务…')

function stepDone(index) {
  if (index === 0) return props.status.game_installed
  if (index === 1) return hasSave.value
  if (index === 2) return props.status.has_token
  return operationRunning.value || Object.values(props.status.shards || {}).some(shard => shard.running)
}

async function refreshUpdate() {
  try {
    const result = await api('/server/update')
    const wasRunning = updateState.status === 'running'
    Object.assign(updateState, result)
    if (installRunning.value) startPolling()
    else {
      clearInterval(pollTimer)
      pollTimer = null
      if (wasRunning) emit('refresh')
    }
  } catch (e) {
    clearInterval(pollTimer)
    pollTimer = null
    ElMessage.error(e.message)
  }
}

function startPolling() {
  clearInterval(pollTimer)
  pollTimer = setInterval(refreshUpdate, 2000)
}

async function install() {
  startingInstall.value = true
  engaged.value = true
  try {
    Object.assign(updateState, await api('/server/update', { method: 'POST', body: { operation: 'update' } }))
    startPolling()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    startingInstall.value = false
  }
}

async function createSave() {
  if (!createForm.name.trim() || creating.value) return
  creating.value = true
  engaged.value = true
  let created = null
  try {
    created = await api('/cluster/create', { method: 'POST', body: { name: createForm.name.trim() } })
    await saveStore.activate(created.dir)
    saveStore.setWorking(created.dir)
    const current = await api(`/cluster/ini?cluster=${encodeURIComponent(created.dir)}`)
    await api('/cluster/ini', { method: 'PUT', body: {
      cluster: created.dir,
      revision: current.revision,
      values: {
        'NETWORK.cluster_name': createForm.name.trim(),
        'NETWORK.cluster_password': createForm.password,
        'GAMEPLAY.max_players': createForm.max_players,
        'GAMEPLAY.game_mode': createForm.game_mode,
      },
    } })
    await saveStore.refresh()
    ElMessage.success(`空存档「${createForm.name.trim()}」已创建`)
    emit('refresh')
  } catch (e) {
    ElMessage.error(created ? `存档已创建，但基础配置保存失败：${e.message}` : e.message)
  } finally {
    creating.value = false
  }
}

async function saveToken() {
  savingToken.value = true
  engaged.value = true
  try {
    await api('/cluster/token', { method: 'PUT', body: { token: token.value.trim(), cluster: targetCluster.value } })
    token.value = ''
    ElMessage.success('Token 已保存')
    emit('refresh')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingToken.value = false
  }
}

async function startServer() {
  startingServer.value = true
  try {
    const result = await api('/server/start', { method: 'POST', body: { shard: 'all', cluster: targetCluster.value } })
    serverStore.track(result, '首次启动完成，森林与洞穴已就绪')
    ElMessage.info('世界正在生成并启动，分片就绪后会自动提示')
    dismissed.value = true
    emit('refresh')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    startingServer.value = false
  }
}

watch(() => [props.status.game_installed, props.status.has_token, hasSave.value], ([installed, hasToken, saveExists]) => {
  if (!installed || !hasToken || !saveExists) engaged.value = true
  if (engaged.value) dismissed.value = false
})

onMounted(async () => {
  try {
    await saveStore.refresh()
    engaged.value = !props.status.game_installed || !props.status.has_token || !hasSave.value
    dismissed.value = !engaged.value
    if (auth.can('server.update')) {
      const version = await api('/server/version')
      if (version.updating) await refreshUpdate()
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
})
onBeforeUnmount(() => clearInterval(pollTimer))
</script>

<style scoped>
.setup-wizard { margin-bottom: 20px; padding: 22px; background: rgba(29, 20, 12, .6); border: 1px solid var(--line); }
.setup-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.setup-heading h2 { margin: 3px 0 5px; color: var(--cream); font-size: 22px; font-weight: 500; }
.setup-heading p, .setup-content p { margin: 0; color: var(--text-dim); line-height: 1.7; }
.setup-steps { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 20px 0; }
.setup-step { display: flex; align-items: center; gap: 9px; padding: 12px; color: var(--muted); border: 1px solid var(--line-soft); }
.setup-step > span { width: 25px; height: 25px; display: grid; place-items: center; flex-shrink: 0; border: 1px solid currentColor; border-radius: 50%; }
.setup-step.active { color: var(--gold-bright); border-color: var(--gold); }
.setup-step.done { color: var(--success); }
.setup-content { padding: 18px; background: rgba(24, 17, 10, .42); }
.setup-content h3 { margin: 0 0 8px; color: var(--cream); font-size: 18px; font-weight: 500; }
.setup-content .el-input { margin: 0; }
.setup-content > .el-input { margin: 16px 0 12px; }
.setup-content .el-button { margin-top: 16px; }
.setup-content .setup-note { margin-top: 5px; color: var(--muted); font-size: 12px; }
.create-save-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 18px; margin-top: 16px; }
.create-save-form .el-select, .create-save-form .el-input-number { width: 100%; }
.setup-progress { margin-top: 16px; }
.setup-progress-heading { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 9px; color: var(--gold-bright); }
.setup-progress-heading strong.failed { color: var(--danger); }
.setup-log { max-height: 240px; margin: 0 0 12px; padding: 14px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; color: #c9b893; background: #110d08; border: 1px solid var(--line-soft); font: 12px/1.65 ui-monospace, monospace; }
@media (max-width: 600px) {
  .setup-wizard { padding: 16px 12px; }
  .setup-steps { gap: 5px; }
  .setup-step { align-items: flex-start; flex-direction: column; padding: 9px; font-size: 12px; }
  .create-save-form { grid-template-columns: 1fr; }
  .setup-progress-heading { flex-direction: column; }
}
</style>
