<template>
  <div class="page world-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">WORLD CUSTOMIZATION</div>
        <h1 class="page-title">世界设置</h1>
      </div>
      <div class="page-actions page-actions--config">
        <SaveScopeSelect />
        <el-tag v-if="!auth.can('world.edit')">只读模式</el-tag>
        <template v-else-if="revision">
          <span v-if="dirtyCount" class="unsaved-count">{{ dirtyCount }} 项未保存</span>
          <el-button size="small" :disabled="!dirtyCount" @click="cancelChanges">取消修改</el-button>
          <el-button type="primary" :disabled="!dirtyCount" :loading="saving" @click="save">应用更改</el-button>
        </template>
      </div>
    </div>

    <div class="world-toolbar">
      <el-radio-group :model-value="shard" @change="changeShard">
        <el-radio-button value="Master">森林</el-radio-button>
        <el-radio-button value="Caves">洞穴</el-radio-button>
      </el-radio-group>
      <div class="spacer" />
      <el-input v-model="filter" placeholder="搜索世界规则" clearable class="world-search">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <el-checkbox v-model="onlyModified">仅看未保存</el-checkbox>
    </div>

    <el-alert v-if="!saveStore.isWorkingActive" type="info" :closable="false" class="world-alert"
              title="这不是当前开服的存档，更改会在该存档下次开服时生效。" />
    <el-alert v-else-if="restartHint" type="success" :closable="false" class="world-alert">
      <template #title>
        <span class="restart-alert-content">
          <span>设置已保存，重启后生效。</span>
          <el-link v-if="auth.can('server.control')" type="success" @click="restartNow">立即重启 →</el-link>
        </span>
      </template>
    </el-alert>

    <el-alert v-if="conflict" type="warning" :closable="false" title="存档已发生变化，已保留当前草稿。请核对后重新加载。">
      <el-button @click="reloadRules">放弃草稿并重载</el-button>
    </el-alert>
    <el-alert v-if="catalogStatus.last_error" type="error" :closable="false" class="world-alert"
              :title="`世界规则目录刷新失败，当前显示旧目录。${catalogStatus.last_error}`" />
    <el-alert v-else-if="catalogStatus.warnings?.length" type="warning" :closable="false" class="world-alert"
              :title="`新版游戏有 ${catalogStatus.warnings.length} 项规则未能自动解析，已保留原存档配置。请重新执行完整性检查或查看更新日志。`" />
    <el-alert v-if="loadError" type="error" :closable="false" :title="loadError">
      <el-button @click="loadSettings">重新加载</el-button>
    </el-alert>
    <div v-else v-loading="loading || saving" class="settings-browser">
      <el-empty v-if="!groups.length && !loading" description="设置目录尚未生成，需要先安装游戏服务端" />
      <template v-else>
        <aside class="settings-nav">
          <div class="settings-nav-title">规则目录</div>
          <button v-for="g in filteredGroups" :key="g.key" class="settings-nav-item"
                  :class="{ active: visibleGroup?.key === g.key }" @click="activeGroup = g.key">
            <span>{{ g.name }}</span><small>{{ g.settings.length }}</small>
          </button>
          <div v-if="!filteredGroups.length" class="settings-no-result">没有匹配的规则</div>
        </aside>

        <section v-if="visibleGroup" class="settings-content">
          <div class="settings-content-head">
            <div><h2>{{ visibleGroup.name }}</h2><p>{{ shard === 'Master' ? '森林世界' : '洞穴世界' }} · {{ visibleGroup.settings.length }} 项规则</p></div>
            <img :src="shard === 'Master' ? '/assets/dstui/icon_evergreen.png?v=4' : '/assets/dstui/icon_worm.png?v=4'" alt="" />
          </div>
          <div class="setting-list">
            <div v-for="s in visibleGroup.settings" :key="s.key" class="setting-item" :class="{ modified: isModified(s.key) }">
              <div class="setting-label">
                <span :title="s.name">{{ s.name }}</span>
                <el-tooltip v-if="s.desc" :content="s.desc" placement="top" :show-after="200">
                  <el-icon class="setting-help"><QuestionFilled /></el-icon>
                </el-tooltip>
                <small v-if="isModified(s.key)">已修改</small>
              </div>
              <CycleSelect v-if="s.type === 'choice' || !s.type" v-model="values[s.key]"
                           :options="s.options.map(o => ({ label: o.name, value: o.value }))"
                           :disabled="!auth.can('world.edit')" @change="markDirty(s.key)" />
              <CycleSelect v-else-if="s.type === 'bool'" v-model="values[s.key]"
                           :options="[{ label: '启用', value: true }, { label: '禁用', value: false }]"
                           :disabled="!auth.can('world.edit')" @change="markDirty(s.key)" />
              <el-input-number v-else-if="s.type === 'number'" v-model="values[s.key]"
                               :disabled="!auth.can('world.edit')" @change="markDirty(s.key)" />
            </div>
          </div>
        </section>
      </template>
    </div>
    <div v-if="dirtyCount && revision" class="mobile-save">
      <span>{{ dirtyCount }} 项未保存</span>
      <el-button size="small" :disabled="saving" @click="cancelChanges">取消修改</el-button>
      <el-button type="primary" :loading="saving" @click="save">应用更改</el-button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { QuestionFilled, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'
import { useServerStore } from '../serverStore'
import { useRestartStore } from '../restartStore'
import CycleSelect from '../components/CycleSelect.vue'
import SaveScopeSelect from '../components/SaveScopeSelect.vue'

import { useDraftGuard } from '../draft'

const auth = useAuthStore()
const saveStore = useSaveStore()
const serverStore = useServerStore()
const restartStore = useRestartStore()
const router = useRouter()
const cluster = computed(() => saveStore.working)
const onlyModified = ref(false)
const shard = ref('Master')
const catalog = ref({ groups: [] })
const values = ref({})
const original = ref({})
const loading = ref(false)
const saving = ref(false)
const filter = ref('')
const restartHint = ref(false)
const activeGroup = ref('')

const groups = computed(() => catalog.value.groups || [])
const catalogStatus = computed(() => catalog.value._status || {})
const filteredGroups = computed(() => {
  let list = groups.value
  if (onlyModified.value) {
    list = list.map(g => ({ ...g, settings: g.settings.filter(s => dirtyKeys.value.includes(s.key)) }))
      .filter(g => g.settings.length)
  }
  if (!filter.value.trim()) return list
  const query = filter.value.trim().toLowerCase()
  return list.map(g => ({ ...g, settings: g.settings.filter(s =>
    s.name.toLowerCase().includes(query) || s.key.toLowerCase().includes(query)) }))
    .filter(g => g.settings.length)
})
const visibleGroup = computed(() =>
  filteredGroups.value.find(g => g.key === activeGroup.value) || filteredGroups.value[0])
const dirtyKeys = computed(() =>
  Object.keys(values.value).filter(k => JSON.stringify(values.value[k]) !== JSON.stringify(original.value[k])))
const dirtyCount = computed(() => dirtyKeys.value.length)

function isModified(key) {
  return JSON.stringify(values.value[key]) !== JSON.stringify(original.value[key])
}
function markDirty() { }

const revision = ref('')
const conflict = ref(false)
async function reloadRules() { if (await allowChange()) loadSettings() }
const loadError = ref('')
let version = 0
const allowChange = useDraftGuard(() => dirtyCount.value > 0, () => saving.value)

async function loadSettings() {
  const id = ++version
  conflict.value = false
  const dir = cluster.value
  const target = shard.value
  revision.value = ''
  loadError.value = ''
  values.value = {}
  original.value = {}
  catalog.value = { groups: [] }
  loading.value = true
  restartHint.value = false
  try {
    if (!dir) {
      await saveStore.refresh()
      if (!cluster.value) throw new Error('没有可编辑的存档')
      return
    }
    const [rules, current] = await Promise.all([
      api(`/worldsettings/catalog?shard=${target}`),
      api(`/worldsettings?shard=${target}&cluster=${encodeURIComponent(dir)}`),
    ])
    if (id !== version || dir !== cluster.value || target !== shard.value) return
    catalog.value = rules
    revision.value = current.revision
    const merged = {}
    for (const group of catalog.value.groups || []) {
      for (const setting of group.settings) {
        merged[setting.key] = current.settings[setting.key] !== undefined ? current.settings[setting.key] : setting.default
      }
    }
    values.value = merged
    original.value = JSON.parse(JSON.stringify(merged))
    activeGroup.value = catalog.value.groups?.[0]?.key || ''
  } catch (e) {
    if (version === id) loadError.value = '规则读取失败，' + e.message
  } finally {
    if (version === id) loading.value = false
  }
}

function changeShard(nextShard) {
  if (saving.value || nextShard === shard.value) return
  if (!dirtyCount.value) {
    shard.value = nextShard
    loadSettings()
    return
  }
  ElMessageBox.confirm('切换分片会放弃当前未保存的修改，是否继续？', '切换世界分片', {
    type: 'warning', confirmButtonText: '放弃并切换', cancelButtonText: '取消',
  }).then(() => {
    shard.value = nextShard
    loadSettings()
  }).catch(() => {})
}

function cancelChanges() {
  if (saving.value || !dirtyCount.value) return
  ElMessageBox.confirm('是否放弃所有未保存的修改？', '取消修改', {
    type: 'warning', confirmButtonText: '是', cancelButtonText: '否', confirmButtonClass: 'el-button--danger',
  }).then(() => {
    values.value = JSON.parse(JSON.stringify(original.value))
    ElMessage.info('已恢复到修改前的状态')
  }).catch(() => {})
}

async function save() {
  if (!revision.value || loading.value || saving.value || !dirtyCount.value) return
  const patch = Object.fromEntries(dirtyKeys.value.map(k => [k, values.value[k]]))
  saving.value = true
  try {
    const result = await api('/worldsettings', {
      method: 'PUT', body: { shard: shard.value, settings: patch, cluster: cluster.value, revision: revision.value },
    })
    original.value = { ...original.value, ...patch }
    revision.value = result.revision
    restartStore.refresh().catch(() => {})
    restartHint.value = saveStore.isWorkingActive
    onlyModified.value = false
    ElMessage.success(result.message)
  } catch (e) {
    if (e.status === 409) conflict.value = true
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

function restartNow() {
  ElMessageBox.confirm('将保存并重启所有分片，期间玩家会掉线。确定重启？', '重启服务器', {
    type: 'warning', confirmButtonText: '重启', cancelButtonText: '取消',
  })
    .then(async () => {
      try {
        const result = await api('/server/restart', { method: 'POST', body: { shard: 'all', cluster: cluster.value } })
        serverStore.track(result, '重启完成，修改已应用')
        restartHint.value = false
        ElMessage.info('服务器正在重启，总览页面会显示进度')
        await router.push({ path: '/dashboard', query: { restart: 'world-settings' } })
      } catch (e) { ElMessage.error(e.message) }
    }).catch(() => {})
}

watch(filteredGroups, list => {
  if (list.length && !list.some(g => g.key === activeGroup.value)) activeGroup.value = list[0].key
})

watch(cluster, loadSettings, { immediate: true, flush: 'sync' })
</script>

<style scoped>
.mobile-save { display: none; }
@media (max-width: 680px) {
  .world-page:has(.mobile-save) .page-actions > :not(.config-scope-select) { display:none; }
  .mobile-save { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:4px; position:sticky; bottom:0; z-index:4; background:#332516; padding:8px 4px; border-top:1px solid var(--gold); font-size:13px; }
}

.unsaved-count { color: var(--gold-bright); font-size: 13px; }
.world-toolbar { display: flex; align-items: center; gap: 14px; margin-bottom: 16px; }
.world-search { width: 220px; }
.world-alert { margin-bottom: 16px; }
.restart-alert-content { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 8px; }
.restart-alert-content :deep(.el-link) { height: auto; line-height: inherit; vertical-align: baseline; }
.settings-browser { min-height: 480px; display: grid; grid-template-columns: 210px minmax(0, 1fr); border: 1px solid var(--line-soft); }
.settings-nav { padding: 14px 10px; background: rgba(28, 19, 11, .46); border-right: 1px solid var(--line-soft); }
.settings-nav-title { padding: 6px 12px 13px; color: var(--gold); font-size: 13px; letter-spacing: 2px; }
.settings-nav-item {
  width: 100%; min-height: 41px; margin: 3px 0; padding: 8px 13px; display: flex; align-items: center; justify-content: space-between;
  position: relative; color: var(--text-dim); background: transparent; border: 1px solid transparent; cursor: pointer; text-align: left;
}
.settings-nav-item small { color: var(--muted); }
.settings-nav-item:hover { color: var(--gold-bright); background: rgba(205, 167, 94, .06); border-color: var(--line-soft); }
.settings-nav-item.active {
  color: var(--gold-bright); background: rgba(205, 167, 94, .08); border-color: var(--gold);
  outline: 1px solid rgba(224, 189, 113, .32); outline-offset: 1px; font-weight: 600;
}
.settings-nav-item.active::after {
  content: ''; width: 7px; height: 7px; position: absolute; left: -5px; top: 50%;
  background: var(--gold); transform: translateY(-50%) rotate(45deg);
}
.settings-nav-item.active small { color: var(--gold); }
.settings-no-result { padding: 20px 10px; color: var(--muted); text-align: center; }
.settings-content { min-width: 0; padding: 20px 24px; }
.settings-content-head { display: flex; align-items: center; justify-content: space-between; padding-bottom: 14px; border-bottom: 1px solid var(--line); }
.settings-content-head h2 { margin: 0; color: var(--cream); font-size: 22px; font-weight: 500; letter-spacing: 2px; }
.settings-content-head p { margin: 5px 0 0; color: var(--muted); font-size: 12px; }
.settings-content-head img { width: 40px; height: 40px; object-fit: contain; opacity: .75; }
.setting-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 28px; }
.setting-item { min-height: 58px; display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 9px 5px; border-bottom: 1px solid var(--line-soft); }
.setting-item.modified { background: linear-gradient(90deg, rgba(218, 177, 98, .08), transparent); }
.setting-label { min-width: 0; display: flex; align-items: center; gap: 7px; color: var(--text); }
.setting-label > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.setting-label small { color: var(--gold); font-size: 10px; white-space: nowrap; }
.setting-help { color: var(--muted); }
@media (max-width: 1050px) {
  .setting-list { grid-template-columns: 1fr; }
}
@media (max-width: 680px) {
  .world-toolbar { align-items: flex-start; flex-wrap: wrap; }
  .world-search { width: 100%; order: 3; }
  .settings-browser { display: block; }
  .settings-nav { display: flex; gap: 4px; overflow-x: auto; border-right: 0; border-bottom: 1px solid var(--line-soft); scrollbar-width: none; }
  .settings-nav::-webkit-scrollbar { display: none; }
  .settings-nav-title { display: none; }
  .settings-nav-item { width: auto; min-width: max-content; }
  .settings-nav-item small { margin-left: 8px; }
  .settings-content { padding: 16px 10px; }
  .setting-item { gap: 10px; }
  .setting-label { flex: 1; max-width: none; flex-wrap: wrap; line-height: 1.45; }
  .setting-label > span { overflow: visible; text-overflow: clip; white-space: normal; }
  .setting-item .cycle-select, .setting-item .el-input-number { flex-shrink: 0; }
}
</style>
