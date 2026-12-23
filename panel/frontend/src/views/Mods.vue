<template>
  <div class="page mods-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">STEAM WORKSHOP</div>
        <h1 class="page-title">模组</h1>
      </div>
      <div class="page-actions page-actions--config">
        <SaveScopeSelect />
        <el-button size="small" @click="exportMods">导出配置</el-button>
        <el-button v-if="auth.can('mods.edit')" size="small" :disabled="loading || !!modsError" @click="importDialog = true">导入配置</el-button>
      </div>
    </div>

    <el-alert v-if="modsError" :title="modsError" type="error" :closable="false">
      <el-button @click="loadMods">重新加载</el-button>
    </el-alert>
    <div v-if="!modsError && !loading" class="mods-toolbar">
      <el-radio-group v-if="separate" v-model="shard" @change="applyModList">
        <el-radio-button value="Master">森林模组</el-radio-button>
        <el-radio-button value="Caves">洞穴模组</el-radio-button>
      </el-radio-group>
      <div v-else class="shared-mode"><strong>森林 + 洞穴</strong><small>共享模组配置</small></div>
      <div class="spacer" />
      <template v-if="auth.can('mods.edit')">
        <el-input v-model="newModId" placeholder="创意工坊 ID 或链接" class="mod-id-input" @keyup.enter="previewNewMod" />
        <el-button :loading="previewLoading" @click="previewNewMod">查询</el-button>
        <el-button type="primary" :loading="adding" @click="addMod">直接添加</el-button>
      </template>
    </div>

    <div class="mod-options">
      <el-checkbox v-model="separate" @change="handleModeChange">高级选项：分别设置</el-checkbox>
      <span v-if="!separate">添加、启停、配置和导入会同时应用到两个分片</span>
      <span v-else>当前只修改{{ shard === 'Master' ? '森林' : '洞穴' }}分片</span>
    </div>

    <div v-if="configsDiffer && !separate" class="sync-warning">
      <div>
        <strong>两个分片的 Mod 配置不一致</strong>
        <p>共享模式需要统一配置。整份复制会包含 Mod 列表、启停状态和全部配置项，不只是当前模组；被覆盖的分片会自动备份。</p>
        <p>若要保留不同配置，请继续分别设置；公共配置需在各分片分别保存。</p>
      </div>
      <div class="sync-actions">
        <el-button size="small" @click="continueSeparate">继续分别设置</el-button>
        <el-button size="small" :disabled="!auth.can('mods.edit')" :loading="syncing" @click="syncNow('Master')">森林覆盖洞穴</el-button>
        <el-button size="small" :disabled="!auth.can('mods.edit')" :loading="syncing" @click="syncNow('Caves')">洞穴覆盖森林</el-button>
      </div>
    </div>

    <el-alert type="info" :closable="false" class="mods-alert"
              :title="saveStore.isWorkingActive ? '新模组将在下次启动时自动下载，配置更改需重启后生效。' : '这不是当前开服存档，模组更改会在该存档开服时生效。'" />
    <el-alert v-if="workshopError" type="warning" :closable="false" class="mods-alert"
              :title="`创意工坊信息暂不可用：${workshopError}`" description="本地模组列表与配置功能不受影响。" />

    <div v-if="!modsError" class="mod-browser" v-loading="loading || modifying || savingEnabled">
      <aside class="mod-list-panel">
        <div class="mod-list-heading">
          <div><span>已安装的模组</span><small>{{ modList.length }} 个</small></div>
          <el-checkbox v-if="modList.length" :model-value="allModsEnabled" :indeterminate="someModsEnabled && !allModsEnabled"
                       :disabled="!auth.can('mods.edit') || savingEnabled" @change="setAllEnabled">全选启用</el-checkbox>
        </div>
        <div v-if="auth.can('mods.edit')" class="mod-batch-bar">
          <span>{{ pendingEnabledCount ? `${pendingEnabledCount} 个模组的启停未保存` : '勾选后统一保存，重启后生效' }}</span>
          <div>
            <el-button size="small" text :disabled="!pendingEnabledCount || savingEnabled" @click="discardEnabledDrafts">撤销</el-button>
            <el-button size="small" type="primary" :disabled="!pendingEnabledCount" :loading="savingEnabled" @click="saveEnabledStates">保存启停</el-button>
          </div>
        </div>
        <div v-if="!modList.length" class="mod-empty">尚未添加任何模组</div>
        <div v-for="row in modList" :key="row.mod_key" class="mod-list-item" role="button" tabindex="0"
             :class="{ active: selectedMod?.mod_key === row.mod_key }" @click="selectedMod = row"
             @keydown.enter.prevent="selectedMod = row" @keydown.space.prevent="selectedMod = row">
          <span class="mod-list-icon"><img :src="workshopFor(row)?.preview_url || '/assets/dstui/icon_purplegem.png?v=4'" alt="" loading="lazy" decoding="async" @error="useFallbackIcon" /></span>
          <span class="mod-list-copy">
            <strong>{{ displayName(row) }}</strong>
            <small>{{ row.local ? '本地模组' : 'workshop-' + row.workshop_id }}</small>
          </span>
          <el-checkbox :model-value="isModEnabled(row)" :disabled="!auth.can('mods.edit') || savingEnabled"
                       :aria-label="`${isModEnabled(row) ? '禁用' : '启用'} ${displayName(row)}`"
                       @click.stop @change="value => stageEnabled(row, value)" />
        </div>
      </aside>

      <section v-if="selectedMod" class="mod-detail">
        <div class="mod-detail-art"><img :src="selectedWorkshop?.preview_url || '/assets/dstui/icon_purplegem.png?v=4'" alt="" decoding="async" @error="useFallbackIcon" /></div>
        <div class="mod-detail-title">
          <div class="page-eyebrow">{{ selectedMod.local ? 'LOCAL MOD' : 'WORKSHOP MOD' }}</div>
          <h2>{{ displayName(selectedMod) }}</h2>
          <div class="mod-tags">
            <el-tag :type="isModEnabled(selectedMod) ? 'success' : 'info'">{{ isModEnabled(selectedMod) ? '已启用' : '已禁用' }}</el-tag>
            <el-tag :type="selectedMod.downloaded ? 'success' : 'warning'">{{ selectedMod.downloaded ? '本地已下载' : '本地待下载' }}</el-tag>
            <el-tag v-if="selectedMod.local">本地</el-tag>
            <el-tag v-else-if="selectedWorkshop && !selectedWorkshop.available" type="danger">工坊不可用</el-tag>
            <el-tag v-else-if="selectedWorkshop && !selectedWorkshop.compatible" type="danger">非 DST 模组</el-tag>
            <el-tag v-else-if="selectedWorkshop?.stale" type="warning">离线缓存</el-tag>
          </div>
        </div>
        <div class="mod-detail-actions">
          <div v-if="auth.can('mods.edit')" class="mod-switch">
            <span>{{ separate ? '在当前分片启用（保存后生效）' : '启用（保存后生效）' }}</span>
            <el-switch :model-value="isModEnabled(selectedMod)" :disabled="savingEnabled" @change="value => stageEnabled(selectedMod, value)" />
          </div>
          <div class="mod-buttons">
            <el-button v-if="!selectedMod.local && auth.can('mods.edit')" :loading="workshopLoading" @click="loadWorkshopDetails(true)">刷新工坊信息</el-button>
            <el-button v-if="selectedWorkshop?.workshop_url" @click="openWorkshop(selectedWorkshop.workshop_url)">创意工坊页面</el-button>
            <el-button v-if="!selectedMod.local" type="primary" @click="openConfig(selectedMod)">{{ auth.can('mods.edit') ? '配置模组' : '查看配置' }}</el-button>
            <el-button v-if="auth.can('mods.edit')" type="danger" @click="removeMod(selectedMod)">移除模组</el-button>
          </div>
        </div>
        <div class="mod-description">
          <details :key="selectedMod.mod_key"><summary>模组简介</summary>
          <p :class="{ 'workshop-description': selectedWorkshop?.description }">{{ selectedWorkshop?.description || `这个模组将作用于${separate ? (shard === 'Master' ? '森林世界' : '洞穴世界') : '森林与洞穴两个世界'}。启用后，服务器会在下次启动时准备所需文件。` }}</p>
          </details>
          <div class="kv"><span>创意工坊 ID</span><b class="mono">{{ selectedMod.workshop_id || '—' }}</b></div>
          <div class="kv"><span>本地版本</span><b>{{ selectedMod.version || '尚未记录' }}</b></div>
          <template v-if="selectedWorkshop">
            <div class="kv"><span>工坊版本</span><b>{{ selectedWorkshop.version || '作者未标记' }}</b></div>
            <div class="kv"><span>当前订阅</span><b>{{ formatNumber(selectedWorkshop.subscriptions) }}</b></div>
            <div class="kv"><span>文件大小</span><b>{{ formatBytes(selectedWorkshop.file_size) }}</b></div>
            <div class="kv"><span>工坊更新时间</span><b>{{ formatDate(selectedWorkshop.time_updated) }}</b></div>
          </template>
          <div v-if="selectedDisplayTags.length" class="workshop-tags">
            <el-tag v-for="tag in selectedDisplayTags" :key="tag" size="small" effect="plain">{{ tagLabel(tag) }}</el-tag>
          </div>
        </div>
      </section>
      <el-empty v-else-if="!loading" class="mod-detail-empty" description="选择一个模组查看详情" />
    </div>

    <el-dialog v-model="previewDialog" title="查询创意工坊模组" width="620px" :close-on-click-modal="false">
      <div v-loading="previewLoading" class="workshop-preview">
        <el-alert v-if="previewError" type="error" :closable="false" :title="previewError" />
        <template v-else-if="previewMod">
          <div class="preview-heading">
            <img :src="previewMod.preview_url || '/assets/dstui/icon_purplegem.png?v=4'" alt="" @error="useFallbackIcon" />
            <div><h3>{{ previewMod.title || '未命名模组' }}</h3><p class="mono">workshop-{{ previewMod.workshop_id }}</p></div>
          </div>
          <el-alert v-if="!previewMod.available" type="error" :closable="false" title="该工坊项目不存在、已隐藏或已删除，不能添加。" />
          <el-alert v-else-if="!previewMod.compatible" type="error" :closable="false" title="该工坊项目不属于饥荒联机版，不能添加。" />
          <div class="preview-stats">
            <span>订阅 <b>{{ formatNumber(previewMod.subscriptions) }}</b></span>
            <span>更新 <b>{{ formatDate(previewMod.time_updated) }}</b></span>
            <span>大小 <b>{{ formatBytes(previewMod.file_size) }}</b></span>
          </div>
          <p class="preview-description">{{ previewMod.description || '作者没有填写简介。' }}</p>
        </template>
      </div>
      <template #footer>
        <el-button @click="previewDialog = false">取消</el-button>
        <el-button v-if="previewMod" @click="openWorkshop(previewMod.workshop_url)">查看工坊页面</el-button>
        <el-button type="primary" :disabled="!previewMod?.available || !previewMod?.compatible" :loading="adding" @click="confirmPreviewAdd">确认添加</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importDialog" title="导入 modoverrides.lua" width="500px" :close-on-click-modal="false">
      <el-alert type="warning" :closable="false" style="margin-bottom: 14px"
                :title="separate ? '导入将整体替换所选分片的 Mod 配置，原配置会自动备份。' : '共享模式下，导入配置将同时替换森林与洞穴，两个分片的原配置都会自动备份。'" />
      <el-form label-position="top">
        <el-form-item v-if="separate" label="目标分片">
          <el-radio-group v-model="importShard">
            <el-radio-button value="Master">森林</el-radio-button>
            <el-radio-button value="Caves">洞穴</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="配置文件">
          <el-upload drag :auto-upload="false" :limit="1" accept=".lua"
                     :on-change="f => importFile = f.raw" :on-remove="() => importFile = null" style="width: 100%">
            <div>拖拽 modoverrides.lua 到此处，或 <em>点击选择</em></div>
          </el-upload>
        </el-form-item>
      </el-form>
      <div v-if="importResult" class="import-result">
        <el-alert type="success" :closable="false"
                  :title="`已导入 ${importResult.total} 个 Mod 配置（创意工坊 ${importResult.workshop_ids.length} 个）`" />
        <div v-if="importResult.local_mods?.length" class="import-warning">
          {{ importResult.local_mods.length }} 个本地 Mod 需手动安装：{{ importResult.local_mods.join('、') }}
        </div>
        <div class="import-summary">新增 {{ importResult.added.length }} 个，移除 {{ importResult.removed.length }} 个；重启后生效。</div>
      </div>
      <template #footer>
        <el-button @click="closeImport">关闭</el-button>
        <el-button type="primary" :disabled="!importFile" :loading="importing" @click="doImport">上传并导入</el-button>
      </template>
    </el-dialog>

    <el-drawer :before-close="closeConfig" v-model="configDrawer" size="560px" :title="drawerTitle">
      <div v-if="configLoading || downloading" class="dl-state">
        <el-icon class="is-loading" :size="28"><Loading /></el-icon>
        <p>{{ downloading ? '正在从创意工坊下载 Mod 信息…' : '读取配置中…' }}</p>
        <p>首次读取通常需要 10~30 秒</p>
      </div>
      <el-result v-else-if="downloadFailed" icon="error" title="Mod 信息下载失败" sub-title="可能是网络问题，请稍后重试">
        <template #extra><el-button type="primary" @click="openConfig(activeMod)">重试</el-button></template>
      </el-result>
      <div v-else class="config-content" :inert="savingConfig">
        <div v-if="activeMeta?.description" class="mod-desc">{{ activeMeta.description }}</div>
        <div class="cfg-toolbar" v-if="configOptions.length && auth.can('mods.edit')">
          <span>共 {{ configOptions.length }} 项配置</span>
          <el-button size="small" text @click="resetAllDefaults">全部恢复默认</el-button>
        </div>
        <el-empty v-if="!configOptions.length" description="该 Mod 没有可配置项" />
        <el-input v-if="configOptions.length" v-model="optionSearch" placeholder="搜索配置名称或说明" clearable />
        <el-checkbox v-if="configOptions.length && auth.can('mods.edit')" v-model="onlyChanged">仅看未保存</el-checkbox>
        <p v-if="configOptions.length && !visibleOptions.length">没有符合条件的配置</p>
        <div v-for="opt in visibleOptions" :key="opt.name" class="cfg-item">
          <div class="cfg-main">
            <div class="cfg-label">
              {{ opt.label || opt.name }}
              <el-tooltip v-if="opt.hover" :content="opt.hover" placement="top" :show-after="150" :max-width="360">
                <el-icon class="setting-help"><QuestionFilled /></el-icon>
              </el-tooltip>
              <small :class="isDefaultValue(opt) ? 'default-value' : 'changed-value'">{{ isDefaultValue(opt) ? '默认' : '已修改' }}</small>
            </div>
            <div v-if="opt.hover" class="cfg-hover">{{ opt.hover }}</div>
          </div>
          <div class="cfg-control">
            <CycleSelect v-if="opt.options?.length" v-model="configValues[opt.name]"
                         :options="opt.options.map(o => ({ label: optionLabel(o), value: o.data }))" :disabled="!auth.can('mods.edit')" />
            <el-input v-else v-model="configValues[opt.name]" :disabled="!auth.can('mods.edit')" />
            <el-button v-if="auth.can('mods.edit') && !isDefaultValue(opt)" size="small" text @click="configValues[opt.name] = opt.default">还原</el-button>
          </div>
        </div>
      </div>
      <template #footer>
        <div v-if="auth.can('mods.edit') && configOptions.length" class="config-footer">
          <span>{{ changedKeys.length }} 项未保存</span>
          <el-button :disabled="savingConfig" @click="closeConfig(() => configDrawer = false)">关闭</el-button>
          <el-button type="primary" :disabled="!changedKeys.length" :loading="savingConfig" @click="saveConfig">保存配置</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Loading, QuestionFilled } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, downloadUrl } from '../api'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'
import { useRestartStore } from '../restartStore'
import CycleSelect from '../components/CycleSelect.vue'
import SaveScopeSelect from '../components/SaveScopeSelect.vue'

import { useDraftGuard } from '../draft'

const auth = useAuthStore()
const saveStore = useSaveStore()
const restartStore = useRestartStore()
const cluster = computed(() => saveStore.working)
const shard = ref('Master')
const sharedSource = ref('Master')
const separate = ref(false)
const masterMods = ref([])
const cavesMods = ref([])
const modList = ref([])
const selectedMod = ref(null)
const loading = ref(false)
const syncing = ref(false)
const newModId = ref('')
const adding = ref(false)
const configDrawer = ref(false)
const activeMod = ref(null)
const activeMeta = ref(null)
const configOptions = ref([])
const configValues = ref({})
const configLoading = ref(false)
const downloading = ref(false)
const downloadFailed = ref(false)
const savingConfig = ref(false)
const importDialog = ref(false)
const importShard = ref('Master')
const importFile = ref(null)
const importing = ref(false)
const importResult = ref(null)
const workshopDetails = ref({})
const workshopLoading = ref(false)
const workshopError = ref('')
const previewDialog = ref(false)
const previewLoading = ref(false)
const previewMod = ref(null)
const previewError = ref('')
let pollTimer = null
let loadVersion = 0
const modsError = ref('')
const optionSearch = ref('')
const onlyChanged = ref(false)
const initialConfig = ref({})
const enabledDrafts = ref({ Master: {}, Caves: {} })
const savingEnabled = ref(false)
const pendingEnabledCount = computed(() => new Set(
  Object.values(enabledDrafts.value).flatMap(states => Object.keys(states)),
).size)
const changedKeys = computed(() => configOptions.value.filter(opt =>
  JSON.stringify(configValues.value[opt.name]) !== JSON.stringify(initialConfig.value[opt.name])
).map(opt => opt.name))
const visibleOptions = computed(() => {
  const query = optionSearch.value.trim().toLowerCase()
  return configOptions.value.filter(opt => (!onlyChanged.value || changedKeys.value.includes(opt.name)) &&
    [opt.label, opt.name, opt.hover].some(t => String(t || '').toLowerCase().includes(query)))
})
const allowClose = useDraftGuard(() => pendingEnabledCount.value > 0 || (configDrawer.value && changedKeys.value.length > 0),
  () => savingConfig.value || savingEnabled.value || syncing.value || adding.value || importing.value || modifying.value)
const modifying = ref(false)
async function closeConfig(done) {
  if (!changedKeys.value.length || await allowClose()) done()
}

const selectedWorkshop = computed(() => workshopFor(selectedMod.value))
const selectedDisplayTags = computed(() => (selectedWorkshop.value?.tags || [])
  .filter(tag => !tag.startsWith('version:') && !tag.startsWith('version_compatible:')))

function workshopFor(row) {
  return row?.workshop_id ? workshopDetails.value[row.workshop_id] || null : null
}

function displayName(row) {
  return workshopFor(row)?.title || row?.name || ''
}

function useFallbackIcon(event) {
  const fallback = '/assets/dstui/icon_purplegem.png?v=4'
  if (!event.currentTarget.src.endsWith(fallback)) event.currentTarget.src = fallback
}

function openWorkshop(url) {
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN')
}

function formatBytes(value) {
  const bytes = Number(value || 0)
  if (!bytes) return '未知'
  if (bytes >= 1048576) return `${(bytes / 1048576).toFixed(1)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function formatDate(value) {
  return value ? new Date(value * 1000).toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' }) : '未知'
}

function tagLabel(tag) {
  return {
    all_clients_require_mod: '所有玩家需要',
    interface: '界面',
    utility: '工具',
    other: '其他',
    server_only: '仅服务端',
    client_only: '仅客户端',
    tweaks: '调整',
    characters: '角色',
    items: '物品',
    map: '地图',
  }[tag] || tag
}

function modSignature(list) {
  const entries = list.map(mod => [mod.mod_key, Boolean(mod.enabled), mod.config || {}])
  entries.sort((a, b) => a[0].localeCompare(b[0]))
  return JSON.stringify(entries)
}

const configsDiffer = computed(() => modSignature(masterMods.value) !== modSignature(cavesMods.value))
const allModsEnabled = computed(() => !!modList.value.length && modList.value.every(isModEnabled))
const someModsEnabled = computed(() => modList.value.some(isModEnabled))

function currentSource() {
  return separate.value ? shard.value : sharedSource.value
}

function originalMod(target, modKey) {
  return (target === 'Master' ? masterMods.value : cavesMods.value).find(mod => mod.mod_key === modKey)
}

function isModEnabled(row) {
  const source = currentSource()
  const states = enabledDrafts.value[source]
  return Object.hasOwn(states, row.mod_key) ? states[row.mod_key] : !!row.enabled
}

function stageEnabled(row, value) {
  if (!ensureShared()) return
  const targets = separate.value ? [shard.value] : ['Master', 'Caves']
  const drafts = { Master: { ...enabledDrafts.value.Master }, Caves: { ...enabledDrafts.value.Caves } }
  for (const target of targets) {
    const original = originalMod(target, row.mod_key)
    if (original && !!original.enabled === !!value) delete drafts[target][row.mod_key]
    else drafts[target][row.mod_key] = !!value
  }
  enabledDrafts.value = drafts
}

function setAllEnabled(value) {
  if (!ensureShared()) return
  for (const row of modList.value) stageEnabled(row, value)
}

function discardEnabledDrafts() {
  enabledDrafts.value = { Master: {}, Caves: {} }
}

function ensureNoEnabledDrafts() {
  if (!pendingEnabledCount.value) return true
  ElMessage.warning('请先保存或撤销模组启停修改')
  return false
}

async function saveEnabledStates() {
  if (!pendingEnabledCount.value || savingEnabled.value || !ensureShared()) return
  const statesByTarget = Object.fromEntries(['Master', 'Caves']
    .filter(target => Object.keys(enabledDrafts.value[target]).length)
    .map(target => [target, { ...enabledDrafts.value[target] }]))
  const changedCount = pendingEnabledCount.value
  savingEnabled.value = true
  try {
    await runForTargets(target => api('/mods/enabled', {
      method: 'PUT', body: { shard: target, states: statesByTarget[target], cluster: cluster.value },
    }), Object.keys(statesByTarget))
    enabledDrafts.value = { Master: {}, Caves: {} }
    ElMessage.success(`已保存 ${changedCount} 个模组的启停状态，重启后生效`)
    await loadMods()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingEnabled.value = false
  }
}

function applyModList() {
  const source = separate.value ? shard.value : sharedSource.value
  modList.value = source === 'Master' ? masterMods.value : cavesMods.value
  selectedMod.value = modList.value.find(mod => mod.mod_key === selectedMod.value?.mod_key) || modList.value[0] || null
}

function separatePreferenceKey() {
  return `dst_mods_separate_${cluster.value}`
}

function saveSeparatePreference() {
  localStorage.setItem(separatePreferenceKey(), separate.value ? '1' : '0')
}

function restoreSeparatePreference() {
  const remembered = localStorage.getItem(separatePreferenceKey()) === '1'
  separate.value = remembered && configsDiffer.value
}

function handleModeChange() {
  if (!separate.value) sharedSource.value = shard.value
  saveSeparatePreference()
  applyModList()
}

function continueSeparate() {
  shard.value = sharedSource.value
  separate.value = true
  saveSeparatePreference()
  applyModList()
}

function ensureShared() {
  if (loading.value || modsError.value || modifying.value) return false
  if (separate.value || !configsDiffer.value) return true
  ElMessage.warning('两个分片配置不同。请整份覆盖，或点击“继续分别设置”后再保存')
  return false
}

async function runForTargets(callback, explicitTargets = null) {
  modifying.value = true
  try {
    const results = await applyToTargets(callback, explicitTargets)
    restartStore.refresh().catch(() => {})
    return results
  } finally {
    modifying.value = false
  }
}

async function applyToTargets(callback, explicitTargets) {
  const targets = explicitTargets || (separate.value ? [shard.value] : ['Master', 'Caves'])
  const results = []
  const completed = []
  for (const target of targets) {
    try {
      results.push(await callback(target))
      completed.push(target)
    } catch (e) {
      if (completed.length) throw new Error(`${completed.join('、')} 已更新，${target} 更新失败：${e.message}`)
      throw e
    }
  }
  return results
}

function exportMods() {
  const source = separate.value ? shard.value : sharedSource.value
  window.open(downloadUrl(`/mods/export?shard=${source}&cluster=${encodeURIComponent(cluster.value)}`), '_blank')
}

async function syncNow(source) {
  if (!ensureNoEnabledDrafts()) return
  const target = source === 'Master' ? 'Caves' : 'Master'
  const sourceName = source === 'Master' ? '森林' : '洞穴'
  const targetName = target === 'Master' ? '森林' : '洞穴'
  try {
    await ElMessageBox.confirm(
      `将用${sourceName}的完整 Mod 配置覆盖${targetName}，包括 Mod 列表、启停状态和全部配置项。${targetName}现有配置会自动备份。确定继续？`,
      '整份覆盖确认',
      { type: 'warning', confirmButtonText: '确认覆盖', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  syncing.value = true
  try {
    await api('/mods/sync', { method: 'POST', body: { source, target, cluster: cluster.value } })
    restartStore.refresh().catch(() => {})
    sharedSource.value = source
    ElMessage.success(`已用${sourceName}配置覆盖${targetName}，两个分片现已统一`)
    await loadMods()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    syncing.value = false
  }
}

async function doImport() {
  if (!importFile.value || !ensureShared() || !ensureNoEnabledDrafts()) return
  importing.value = true
  importResult.value = null
  try {
    const results = await runForTargets(async target => {
      const form = new FormData()
      form.append('shard', target)
      form.append('cluster', cluster.value)
      form.append('file', importFile.value)
      return api('/mods/import', { method: 'POST', formData: form })
    }, separate.value ? [importShard.value] : null)
    importResult.value = results[results.length - 1]
    ElMessage.success(separate.value ? '导入成功' : '已导入并同步到两个分片')
    await loadMods()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    importing.value = false
  }
}

function closeImport() {
  importDialog.value = false
  importFile.value = null
  importResult.value = null
}

const drawerTitle = computed(() => {
  if (!activeMod.value) return 'Mod 配置'
  const scope = separate.value ? (shard.value === 'Master' ? '森林' : '洞穴') : '森林与洞穴共享'
  return `配置：${activeMod.value.name} · ${scope}`
})

async function loadWorkshopDetails(refresh = false) {
  if (workshopLoading.value) return
  const ids = [...new Set([...masterMods.value, ...cavesMods.value]
    .filter(mod => !mod.local && mod.workshop_id).map(mod => mod.workshop_id))]
  if (!ids.length) {
    workshopDetails.value = {}
    workshopError.value = ''
    return
  }
  workshopLoading.value = true
  workshopError.value = ''
  try {
    for (let offset = 0; offset < ids.length; offset += 50) {
      const batch = ids.slice(offset, offset + 50)
      const data = await api(`/mods/workshop?ids=${encodeURIComponent(batch.join(','))}&refresh=${refresh}`)
      for (const detail of data.details) workshopDetails.value[detail.workshop_id] = detail
      const errors = Object.values(data.errors || {})
      if (errors.length) workshopError.value = errors[0]
    }
    if (refresh) ElMessage.success('创意工坊信息已刷新')
  } catch (e) {
    workshopError.value = e.message
    if (refresh) ElMessage.error(e.message)
  } finally {
    workshopLoading.value = false
  }
}

async function loadMods() {
  if (!cluster.value) return
  const id = ++loadVersion
  modsError.value = ''
  loading.value = true
  try {
    const query = target => `/mods?shard=${target}&cluster=${encodeURIComponent(cluster.value)}`
    const [master, caves] = await Promise.all([api(query('Master')), api(query('Caves'))])
    if (id !== loadVersion) return
    masterMods.value = master.mods
    cavesMods.value = caves.mods
    restoreSeparatePreference()
    discardEnabledDrafts()
    applyModList()
    loadWorkshopDetails()
  } catch (e) {
    if (id !== loadVersion) return
    masterMods.value = []
    cavesMods.value = []
    applyModList()
    modsError.value = '读取模组失败，' + e.message
  } finally {
    if (id === loadVersion) loading.value = false
  }
}

async function previewNewMod() {
  const id = newModId.value.trim()
  if (!id) return ElMessage.warning('请输入创意工坊 ID 或链接')
  previewDialog.value = true
  previewLoading.value = true
  previewMod.value = null
  previewError.value = ''
  try {
    const data = await api(`/mods/workshop?ids=${encodeURIComponent(id)}`)
    previewMod.value = data.details[0] || null
    if (!previewMod.value) throw new Error(Object.values(data.errors || {})[0] || '没有查询到创意工坊信息')
    workshopDetails.value[previewMod.value.workshop_id] = previewMod.value
  } catch (e) {
    previewError.value = e.message
  } finally {
    previewLoading.value = false
  }
}

async function confirmPreviewAdd() {
  if (await addMod()) previewDialog.value = false
}

async function addMod() {
  const id = newModId.value.trim()
  if (!id || !ensureShared() || !ensureNoEnabledDrafts()) return false
  adding.value = true
  try {
    const results = await runForTargets(target =>
      api('/mods/add', { method: 'POST', body: { shard: target, workshop_id: id, cluster: cluster.value } }))
    ElMessage.success(separate.value ? results[0].message : '已添加并同步到森林与洞穴，下次启动时自动下载')
    newModId.value = ''
    await loadMods()
    return true
  } catch (e) {
    ElMessage.error(e.message)
    await loadMods()
    return false
  } finally {
    adding.value = false
  }
}

function removeMod(row) {
  if (!ensureShared() || !ensureNoEnabledDrafts()) return
  const scope = separate.value ? shard.value : '森林与洞穴'
  ElMessageBox.confirm(`确定从 ${scope} 移除「${row.name}」？`, '移除 Mod', {
    type: 'error', confirmButtonText: '移除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger',
  })
    .then(async () => {
      try {
        await runForTargets(target =>
          api('/mods/remove', { method: 'POST', body: { shard: target, workshop_id: row.mod_key, cluster: cluster.value } }))
        ElMessage.success(separate.value ? '已移除' : '已从两个分片移除')
        await loadMods()
      } catch (e) {
        ElMessage.error(e.message)
        await loadMods()
      }
    }).catch(() => {})
}

function optionLabel(option) {
  if (option.description !== undefined && option.description !== null) return String(option.description)
  return String(option.data)
}

function isDefaultValue(option) {
  return JSON.stringify(configValues.value[option.name]) === JSON.stringify(option.default)
}

function applyMeta(meta) {
  activeMeta.value = meta
  const options = Array.isArray(meta.config_options) ? meta.config_options : []
  configOptions.value = options
    .filter(option => option && typeof option === 'object' && typeof option.name === 'string')
    .map(option => ({
      ...option,
      options: Array.isArray(option.options)
        ? option.options.filter(choice => choice && typeof choice === 'object')
        : [],
    }))
  const values = {}
  for (const option of configOptions.value) {
    values[option.name] = activeMod.value.config?.[option.name] !== undefined
      ? activeMod.value.config[option.name] : option.default
  }
  configValues.value = values
  initialConfig.value = { ...values }
}

async function fetchMeta(workshopId) {
  const meta = await api(`/mods/meta?workshop_id=${workshopId}`)
  if (!configDrawer.value || workshopId !== activeMod.value?.workshop_id) return true
  if (meta._downloaded) {
    downloading.value = false
    applyMeta(meta)
    return true
  }
  if (meta.download_failed) {
    downloading.value = false
    downloadFailed.value = true
    return true
  }
  downloading.value = true
  return false
}

async function openConfig(row) {
  optionSearch.value = ''
  onlyChanged.value = false
  activeMod.value = row
  activeMeta.value = null
  configDrawer.value = true
  configLoading.value = true
  downloading.value = false
  downloadFailed.value = false
  configOptions.value = []
  configValues.value = {}
  clearInterval(pollTimer)
  try {
    const done = await fetchMeta(row.workshop_id)
    if (!done && configDrawer.value && row === activeMod.value) {
      pollTimer = setInterval(async () => {
        try {
          if (await fetchMeta(row.workshop_id)) clearInterval(pollTimer)
        } catch {
          clearInterval(pollTimer)
          downloading.value = false
          downloadFailed.value = true
        }
      }, 3000)
    }
  } catch (e) {
    ElMessage.error(e.message)
    downloadFailed.value = true
  } finally {
    configLoading.value = false
  }
}

function resetAllDefaults() {
  const values = { ...configValues.value }
  for (const option of configOptions.value) values[option.name] = option.default
  configValues.value = values
}

async function saveConfig() {
  if (!ensureShared() || !ensureNoEnabledDrafts()) return
  savingConfig.value = true
  try {
    const results = await runForTargets(target => api('/mods/config', {
      method: 'PUT',
      body: { shard: target, workshop_id: activeMod.value.workshop_id, config: configValues.value, cluster: cluster.value },
    }))
    ElMessage.success(results[results.length - 1].message)
    configDrawer.value = false
    await loadMods()
  } catch (e) {
    ElMessage.error(e.message)
    await loadMods()
  } finally {
    savingConfig.value = false
  }
}

onMounted(async () => {
  if (!saveStore.loaded) await saveStore.refresh()
  await loadMods()
})
watch(() => saveStore.working, () => {
  separate.value = false
  masterMods.value = []
  cavesMods.value = []
  applyModList()
  if (saveStore.loaded) loadMods()
}, { flush: 'sync' })
watch(configDrawer, open => {
  if (!open) clearInterval(pollTimer)
})
onBeforeUnmount(() => clearInterval(pollTimer))
</script>

<style scoped>
.mods-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.shared-mode { display: flex; align-items: baseline; gap: 10px; color: var(--gold-bright); }
.shared-mode strong { font-size: 17px; font-weight: 500; letter-spacing: 1px; }
.shared-mode small { color: var(--muted); }
.mod-options { display: flex; align-items: center; gap: 16px; margin-bottom: 14px; }
.mod-options > span { color: var(--muted); font-size: 12px; }
.sync-warning { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 14px; padding: 14px 16px; color: var(--gold-bright); background: rgba(89, 58, 23, .4); border: 1px solid var(--line); }
.sync-warning strong { font-weight: 500; }
.sync-warning p { margin: 5px 0 0; color: var(--text-dim); font-size: 12px; }
.sync-actions { display: flex; flex-shrink: 0; gap: 6px; flex-wrap: wrap; }
.sync-actions .el-button + .el-button { margin-left: 0; }
.mod-id-input { width: 260px; }
.mods-alert { margin-bottom: 16px; }
.mod-browser { min-height: 500px; display: grid; grid-template-columns: minmax(300px, .85fr) minmax(0, 1.4fr); border: 1px solid var(--line-soft); }
.mod-list-panel { padding: 12px 10px; background: rgba(28, 19, 11, .45); border-right: 1px solid var(--line-soft); }
.mod-list-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 12px 14px; color: var(--gold); }
.mod-list-heading > div { display: flex; align-items: baseline; gap: 8px; }
.mod-list-heading small { color: var(--muted); }
.mod-list-heading :deep(.el-checkbox__label) { padding-left: 5px; font-size: 12px; }
.mod-batch-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 0 4px 10px; padding: 9px 8px; background: rgba(217, 177, 103, .06); border: 1px solid var(--line-soft); }
.mod-batch-bar > span { color: var(--muted); font-size: 11px; line-height: 1.5; }
.mod-batch-bar > div { display: flex; flex-shrink: 0; gap: 5px; }
.mod-batch-bar .el-button + .el-button { margin-left: 0; }
.mod-list-item {
  width: 100%; min-height: 68px; display: flex; align-items: center; gap: 12px; padding: 9px 12px;
  color: var(--text); background: transparent; border: 0; border-top: 1px solid var(--line-soft); cursor: pointer; text-align: left;
}
.mod-list-item:hover { background: rgba(217, 177, 103, .07); }
.mod-list-item.active { color: var(--gold-bright); background: rgba(217, 177, 103, .12); box-shadow: 2px 0 var(--gold) inset; }
.mod-list-icon { width: 45px; height: 45px; flex-shrink: 0; display: grid; place-items: center; background: #2b1e12; border: 1px solid var(--line-soft); }
.mod-list-icon img { width: 34px; height: 34px; object-fit: contain; }
.mod-list-copy { flex: 1; min-width: 0; }
.mod-list-copy strong { display: block; overflow: hidden; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
.mod-list-copy small { display: block; margin-top: 5px; overflow: hidden; color: var(--muted); font: 11px ui-monospace, monospace; text-overflow: ellipsis; white-space: nowrap; }
.mod-list-item > :deep(.el-checkbox) { height: 32px; margin-right: 0; }
.mod-list-item > :deep(.el-checkbox__inner) { width: 17px; height: 17px; }
.mod-empty { padding: 60px 20px; color: var(--muted); text-align: center; }
.mod-detail { display: grid; grid-template-columns: auto 1fr; align-content: start; gap: 20px 24px; padding: 32px; }
.mod-detail-art { width: 94px; height: 94px; display: grid; place-items: center; background: #2a1d11; border: 1px solid var(--line); }
.mod-detail-art img { width: 70px; height: 70px; object-fit: contain; }
.mod-detail-title { min-width: 0; }
.mod-detail-title h2 { margin: 5px 0 12px; color: var(--cream); font-size: 27px; font-weight: 500; line-height: 1.4; overflow-wrap: anywhere; }
.mod-tags { display: flex; gap: 6px; flex-wrap: wrap; }
.mod-description { grid-column: 1 / -1; padding: 18px 22px; background: rgba(26, 18, 10, .45); border-top: 1px solid var(--line-soft); border-bottom: 1px solid var(--line-soft); }
.mod-description p { margin: 0 0 14px; color: var(--text-dim); line-height: 1.8; }
.mod-description .workshop-description { max-height: 190px; padding-right: 8px; overflow-y: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
.workshop-tags { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 12px; }
.workshop-preview { min-height: 120px; }
.preview-heading { display: flex; align-items: center; gap: 16px; margin-bottom: 16px; }
.preview-heading img { width: 88px; height: 88px; flex-shrink: 0; object-fit: cover; background: #2a1d11; border: 1px solid var(--line); }
.preview-heading h3 { margin: 0 0 6px; color: var(--cream); font-size: 22px; font-weight: 500; overflow-wrap: anywhere; }
.preview-heading p { margin: 0; color: var(--muted); }
.preview-stats { display: flex; gap: 10px 24px; flex-wrap: wrap; margin: 16px 0; color: var(--muted); font-size: 13px; }
.preview-stats b { margin-left: 4px; color: var(--text); font-weight: 500; }
.preview-description { max-height: 220px; margin: 0; padding: 14px; overflow-y: auto; color: var(--text-dim); background: rgba(24, 17, 10, .5); border: 1px solid var(--line-soft); line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.mod-detail-actions { grid-column: 1 / -1; display: flex; align-items: center; justify-content: space-between; gap: 18px; }
.mod-switch { display: flex; align-items: center; gap: 12px; color: var(--text-dim); }
.mod-buttons { display: flex; gap: 8px; flex-wrap: wrap; margin-left: auto; }
.mod-buttons .el-button + .el-button { margin-left: 0; }
.mod-detail-empty { align-self: center; }
.import-warning { margin-top: 8px; color: var(--gold-bright); font-size: 13px; }
.import-summary { margin-top: 8px; color: var(--text-dim); font-size: 13px; }
.dl-state { padding: 60px 0; color: var(--text-dim); text-align: center; }
.dl-state p:last-child { color: var(--muted); font-size: 12px; }
.config-content { padding: 0 4px; }
.mod-desc { max-height: 150px; margin-bottom: 14px; padding: 12px 14px; overflow-y: auto; color: var(--text-dim); background: rgba(24, 17, 10, .5); border: 1px solid var(--line-soft); line-height: 1.7; white-space: pre-wrap; }
.cfg-toolbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; color: var(--text-dim); }
.cfg-item { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 13px 0; border-bottom: 1px solid var(--line-soft); }
.cfg-main { flex: 1; min-width: 0; }
.cfg-label { display: flex; align-items: center; gap: 6px; }
.cfg-label small { font-size: 10px; }
.default-value { color: var(--muted); }
.changed-value { color: var(--gold-bright); }
.setting-help { color: var(--muted); }
.cfg-hover { margin-top: 4px; color: var(--muted); font-size: 12px; line-height: 1.5; }
.cfg-control { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
.mod-description summary { cursor:pointer; color:var(--gold-bright); padding-bottom:8px; }
.config-footer { display:flex; flex-wrap:wrap; gap:6px; align-items:center; justify-content:flex-end; }
.config-footer span { margin-right:auto; font-size:13px; }
@media (max-width: 850px) {
  .mod-browser { grid-template-columns: 1fr; }
  .mod-list-panel { max-height: 330px; overflow-y: auto; border-right: 0; border-bottom: 1px solid var(--line-soft); }
  .mod-detail { padding: 22px 16px; }
  .cfg-item { align-items: flex-start; flex-direction: column; }
  .cfg-control { width: 100%; }
  .cfg-control .cycle-select, .cfg-control .el-input { flex: 1; width: auto; }
}
@media (max-width: 620px) {
  .mods-toolbar { flex-wrap: wrap; }
  .mod-options { align-items: flex-start; flex-direction: column; gap: 5px; }
  .sync-warning { align-items: flex-start; flex-direction: column; }
  .sync-actions { width: 100%; }
  .mod-id-input { width: 100%; order: 3; }
  .mod-detail-art { width: 64px; height: 64px; }
  .mod-detail-art img { width: 48px; height: 48px; }
  .mod-detail-title h2 { font-size: 22px; }
  .mod-detail-actions { align-items: flex-start; flex-direction: column; }
  .mod-buttons { margin-left: 0; }
}
</style>
