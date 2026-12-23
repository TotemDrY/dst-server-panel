<template>
  <div class="page migration-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">CONFIGURATION TRANSFER</div>
        <h1 class="page-title">配置迁移</h1>
        <div class="page-desc">在存档之间对齐配置，或保存为可跨机器导入的模板。</div>
      </div>
      <div class="page-actions">
        <el-button v-if="auth.can('saves.manage')" @click="openImport">导入模板</el-button>
      </div>
    </div>

    <el-alert v-if="saveStore.loaded && saveStore.clusters.length === 1 && form.source_type === 'save'"
              title="当前只有一个存档。请先新建目标存档，或选择配置模板作为来源。" type="info" :closable="false" />
    <section class="transfer-panel" v-loading="applying">
      <div class="endpoint-grid">
        <div class="endpoint-card">
          <div class="endpoint-heading"><span>配置来源</span><small>SOURCE</small></div>
          <el-radio-group v-model="form.source_type" size="small">
            <el-radio-button value="save">现有存档</el-radio-button>
            <el-radio-button value="template">配置模板</el-radio-button>
          </el-radio-group>
          <el-select v-if="form.source_type === 'save'" v-model="form.source_id" class="endpoint-select" placeholder="选择来源存档">
            <el-option v-for="cluster in saveStore.clusters" :key="cluster.dir" :value="cluster.dir"
                       :label="`${cluster.name}（${cluster.dir}）`" />
          </el-select>
          <el-select v-else v-model="form.source_id" class="endpoint-select" placeholder="选择配置模板">
            <el-option v-for="template in templates" :key="template.id" :value="template.id"
                       :label="`${template.name} · ${template.modules.length} 个模块`" />
          </el-select>
          <div class="endpoint-actions">
            <el-button v-if="form.source_type === 'save' && auth.can('saves.manage')" text type="primary"
                       :disabled="!form.source_id || !form.modules.length" @click="openTemplateDialog">存为模板</el-button>
            <template v-else-if="selectedTemplate">
              <el-button text @click="exportTemplate">导出</el-button>
              <el-button v-if="auth.can('saves.manage')" text type="danger" @click="removeTemplate">删除</el-button>
            </template>
          </div>
        </div>

        <div class="transfer-arrow">→</div>

        <div class="endpoint-card">
          <div class="endpoint-heading"><span>目标存档</span><small>TARGET</small></div>
          <el-select v-model="form.target_cluster" class="endpoint-select" placeholder="选择目标存档">
            <el-option v-for="cluster in targetClusters" :key="cluster.dir" :value="cluster.dir"
                       :label="`${cluster.name}（${cluster.dir}）`" />
          </el-select>
          <p class="endpoint-note">应用前会备份目标配置文件。默认保持当前运行状态。两个分片都在线时，预览后可选择重启。</p>
        </div>
      </div>

      <div class="module-heading">
        <div><h2>选择迁移内容</h2><p>世界设置包含生成规则，Mod 配置包含启停状态和全部参数。</p></div>
        <el-button text type="primary" @click="toggleAllModules">{{ allModulesSelected ? '清空' : '全选' }}</el-button>
      </div>
      <el-checkbox-group v-model="form.modules" class="module-grid">
        <el-checkbox v-for="module in moduleOptions" :key="module.key" :value="module.key" class="module-option"
                     :disabled="form.source_type === 'template' && selectedTemplate && !selectedTemplate.modules.includes(module.key)">
          <span>{{ module.label }}</span><small>{{ module.group }}</small>
        </el-checkbox>
      </el-checkbox-group>

      <div class="transfer-options">
        <div v-if="auth.can('settings.edit')" class="option-field">
          <label>Klei Token（可选）</label>
          <el-select v-model="form.credential_id" clearable placeholder="不迁移 Token">
            <el-option v-for="credential in credentials" :key="credential.id" :value="credential.id"
                       :label="`${credential.name} · ${credential.preview}`" />
          </el-select>
        </div>
        <div class="option-field">
          <label id="list-mode-label">名单应用方式</label>
          <div class="list-mode-actions" role="group" aria-labelledby="list-mode-label">
            <el-button :type="form.list_mode === 'merge' ? 'primary' : 'default'"
                       :aria-pressed="form.list_mode === 'merge'" @click="form.list_mode = 'merge'">合并保留</el-button>
            <el-button :type="form.list_mode === 'replace' ? 'primary' : 'default'"
                       :aria-pressed="form.list_mode === 'replace'" @click="form.list_mode = 'replace'">完全替换</el-button>
          </div>
        </div>
      </div>

      <div class="transfer-footer">
        <el-checkbox v-if="previewData?.running && auth.can('server.control')" v-model="restartAfter">应用后重启并等待就绪</el-checkbox>
        <span v-else></span>
        <div>
          <el-button :loading="previewing" :disabled="!canPreview" @click="preview">预览差异</el-button>
          <el-button v-if="auth.can('saves.manage')" type="primary" :loading="applying"
                     :disabled="!previewData || !previewData.change_count" @click="apply">应用所选配置</el-button>
        </div>
      </div>
    </section>

    <section v-if="previewData" class="preview-panel">
      <div class="section-heading">
        <h2>差异预览</h2><small>{{ previewData.change_count }} 项变化</small>
      </div>
      <el-empty v-if="!previewData.change_count" description="来源与目标的所选配置一致" :image-size="70" />
      <el-tabs v-else v-model="activePreview">
        <el-tab-pane v-for="module in previewData.modules" :key="module.key" :name="module.key">
          <template #label>{{ module.label }}<span class="change-badge">{{ module.change_count }}</span></template>
          <el-alert v-if="module.truncated" type="info" :closable="false" class="preview-note"
                    title="变化较多，此处仅显示前 200 项，应用时仍会处理全部配置。" />
          <el-table v-if="module.changes.length" :data="module.changes" max-height="460" class="preview-table">
            <el-table-column prop="item" label="配置项 / ID" min-width="220" show-overflow-tooltip />
            <el-table-column prop="before" label="目标当前值" min-width="180" show-overflow-tooltip />
            <el-table-column prop="after" label="应用后" min-width="180" show-overflow-tooltip />
          </el-table>
          <el-empty v-else description="该模块配置一致" :image-size="60" />
        </el-tab-pane>
      </el-tabs>
    </section>

    <el-dialog v-model="templateDialog" title="保存配置模板" width="460px" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="saveTemplate">
        <el-form-item label="模板名称"><el-input v-model="templateName" maxlength="64" autofocus placeholder="例如：长期档基础配置" /></el-form-item>
      </el-form>
      <p class="dialog-note">将保存当前勾选的 {{ form.modules.length }} 个模块。Token 通过凭证库单独管理和应用。</p>
      <template #footer>
        <el-button @click="templateDialog = false">取消</el-button>
        <el-button type="primary" :loading="savingTemplate" @click="saveTemplate">保存模板</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importDialog" title="导入配置模板" width="500px" :close-on-click-modal="false">
      <el-upload drag :auto-upload="false" :limit="1" accept=".json"
                 :on-change="file => importFile = file.raw" :on-remove="() => importFile = null">
        <div>选择 .dst-template.json 文件，或 <em>点击上传</em></div>
      </el-upload>
      <p class="dialog-note">模板用于迁移配置，游戏世界进度仍通过存档 ZIP 迁移。</p>
      <template #footer>
        <el-button @click="importDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!importFile" :loading="importing" @click="importTemplate">导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { api, downloadUrl } from '../api'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'
import { useServerStore } from '../serverStore'
import { useRestartStore } from '../restartStore'

const auth = useAuthStore()
const saveStore = useSaveStore()
const serverStore = useServerStore()
const restartStore = useRestartStore()
const router = useRouter()
const templates = ref([])
const credentials = ref([])
const previewData = ref(null)
const activePreview = ref('')
const previewing = ref(false)
const applying = ref(false)
const restartAfter = ref(false)
const templateDialog = ref(false)
const templateName = ref('')
const savingTemplate = ref(false)
const importDialog = ref(false)
const importFile = ref(null)
const importing = ref(false)
const moduleOptions = [
  { key: 'cluster', label: '集群设置', group: '名称、简介、玩法与人数' },
  { key: 'world_Master', label: '森林世界设置', group: '世界生成与规则' },
  { key: 'world_Caves', label: '洞穴世界设置', group: '世界生成与规则' },
  { key: 'mods_Master', label: '森林 Mod 配置', group: 'Mod 列表与参数' },
  { key: 'mods_Caves', label: '洞穴 Mod 配置', group: 'Mod 列表与参数' },
  { key: 'whitelist', label: '白名单', group: '玩家 ID 列表' },
  { key: 'blocklist', label: '黑名单', group: '玩家 ID 列表' },
  { key: 'adminlist', label: '管理员名单', group: '玩家 ID 列表' },
]
const form = reactive({
  source_type: 'save', source_id: '', target_cluster: '',
  modules: moduleOptions.map(module => module.key), list_mode: 'merge', credential_id: null,
})

const targetClusters = computed(() => saveStore.clusters.filter(cluster =>
  form.source_type !== 'save' || cluster.dir !== form.source_id))
const selectedTemplate = computed(() => templates.value.find(item => item.id === form.source_id))
const availableModules = computed(() => form.source_type === 'template'
  ? selectedTemplate.value?.modules || [] : moduleOptions.map(m => m.key))
const allModulesSelected = computed(() => availableModules.value.length > 0 &&
  availableModules.value.every(key => form.modules.includes(key)))
const canPreview = computed(() => form.source_id && form.target_cluster && (form.modules.length || form.credential_id))

function payload() {
  return {
    source_type: form.source_type, source_id: form.source_id,
    target_cluster: form.target_cluster, modules: [...form.modules],
    list_mode: form.list_mode, credential_id: form.credential_id || null,
  }
}

function invalidatePreview() { previewData.value = null; restartAfter.value = false }
watch(form, invalidatePreview, { deep: true })
watch(() => form.source_type, () => {
  form.source_id = form.source_type === 'save'
    ? saveStore.activeDir || saveStore.clusters[0]?.dir || ''
    : templates.value[0]?.id || ''
  ensureDistinctTarget()
})
watch(() => form.source_id, ensureDistinctTarget)
watch(selectedTemplate, template => {
  if (form.source_type === 'template') form.modules = template ? [...template.modules] : []
})

function ensureDistinctTarget() {
  if (form.source_type === 'save' && form.target_cluster === form.source_id) {
    form.target_cluster = targetClusters.value[0]?.dir || ''
  }
}

function toggleAllModules() {
  form.modules = allModulesSelected.value ? [] : [...availableModules.value]
}

async function loadTemplates() {
  templates.value = (await api('/templates')).templates
  if (form.source_type === 'template' && !templates.value.some(item => item.id === form.source_id)) {
    form.source_id = templates.value[0]?.id || ''
  }
}

async function preview() {
  previewing.value = true
  try {
    const request = payload()
    invalidatePreview()
    const result = await api('/migration/preview', { method: 'POST', body: request })
    if (JSON.stringify(request) !== JSON.stringify(payload())) return
    previewData.value = result
    activePreview.value = previewData.value.modules.find(module => module.changed)?.key
      || previewData.value.modules[0]?.key || ''
  } catch (e) {
    previewData.value = null
    ElMessage.error(e.message)
  } finally {
    previewing.value = false
  }
}

async function apply() {
  const review = previewData.value
  if (!review?.change_count || applying.value) return
  const body = { ...payload(), revision: review.revision }
  const restart = review.running && restartAfter.value && auth.can('server.control')
  const target = saveStore.clusters.find(c => c.dir === body.target_cluster)
  const source = selectedTemplate.value?.name || body.source_id
  const effect = restart ? '将保存并重启森林和洞穴，在线玩家会掉线。' : '保持当前运行状态。'
  try {
    await ElMessageBox.confirm(
      `从「${source}」向「${target?.name} · ${body.target_cluster}」应用 ${review.change_count} 项变化。${effect}`,
      '应用配置', { type: 'warning', confirmButtonText: restart ? '应用并重启' : '应用', cancelButtonText: '取消' })
    if (review !== previewData.value) return
    applying.value = true
    const result = await api('/migration/apply', { method: 'POST', body })
    restartStore.refresh().catch(() => {})
    invalidatePreview()
    await saveStore.refresh().catch(() => ElMessage.warning('配置已应用，存档列表需要刷新'))
    if (result.restart_required && restart) {
      try {
        const restartJob = await api('/server/restart', { method: 'POST', body: { shard: 'all', cluster: body.target_cluster } })
        serverStore.track(restartJob, '重启完成，迁移配置已应用')
        await router.push({ path: '/dashboard', query: { restart: 'migration' } })
        return
      } catch (e) {
        ElMessage.error(`配置已应用，但重启未能启动：${e.message}`)
        return
      }
    }
    ElMessage.success(result.restart_required ? '配置已应用，重启后生效' : '配置已应用到目标存档')
    await preview()
  } catch (e) {
    if (e.status === 409) {
      invalidatePreview()
      ElMessage.warning('来源、目标或运行状态已变化，请重新预览差异')
    } else if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message)
  } finally {
    applying.value = false
  }
}

function openTemplateDialog() {
  templateName.value = ''
  templateDialog.value = true
}

async function saveTemplate() {
  if (!templateName.value.trim()) return ElMessage.warning('请输入模板名称')
  savingTemplate.value = true
  try {
    await api('/templates', { method: 'POST', body: {
      name: templateName.value.trim(), source_cluster: form.source_id, modules: [...form.modules],
    } })
    templateDialog.value = false
    await loadTemplates()
    ElMessage.success('配置模板已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingTemplate.value = false
  }
}

function exportTemplate() {
  if (selectedTemplate.value) window.open(downloadUrl(`/templates/${selectedTemplate.value.id}/export`), '_blank')
}

async function removeTemplate() {
  if (!selectedTemplate.value) return
  try {
    await ElMessageBox.confirm(`确定删除模板「${selectedTemplate.value.name}」？`, '删除模板', { type: 'warning' })
    await api(`/templates/${selectedTemplate.value.id}`, { method: 'DELETE' })
    await loadTemplates()
    ElMessage.success('模板已删除')
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message)
  }
}

function openImport() {
  importFile.value = null
  importDialog.value = true
}

async function importTemplate() {
  if (!importFile.value) return
  importing.value = true
  try {
    const data = new FormData()
    data.append('file', importFile.value)
    const result = await api('/templates/import', { method: 'POST', formData: data })
    await loadTemplates()
    form.source_type = 'template'
    form.source_id = result.template.id
    importDialog.value = false
    ElMessage.success('配置模板已导入')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    importing.value = false
  }
}

onMounted(async () => {
  try {
    await saveStore.refresh()
    form.source_id = saveStore.activeDir || saveStore.clusters[0]?.dir || ''
    form.target_cluster = saveStore.clusters.find(cluster => cluster.dir !== form.source_id)?.dir || ''
    await Promise.all([
      loadTemplates(),
      auth.can('settings.edit')
        ? api('/credentials').then(data => { credentials.value = data.credentials })
        : Promise.resolve(),
    ])
  } catch (e) {
    ElMessage.error(e.message)
  }
})
</script>

<style scoped>
.transfer-panel, .preview-panel { padding: 22px; background: rgba(29, 20, 12, .35); border: 1px solid var(--line-soft); }
.preview-panel { margin-top: 20px; }
.endpoint-grid { display: grid; grid-template-columns: minmax(0, 1fr) 42px minmax(0, 1fr); gap: 16px; align-items: stretch; }
.endpoint-card { min-width: 0; padding: 18px; background: rgba(24, 17, 10, .42); border: 1px solid var(--line-soft); }
.endpoint-heading { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 14px; color: var(--cream); font-size: 17px; }
.endpoint-heading small { color: var(--muted); font-size: 10px; letter-spacing: 1px; }
.endpoint-select { width: 100%; margin-top: 14px; }
.endpoint-actions { min-height: 32px; margin-top: 8px; }
.endpoint-note { margin: 16px 0 0; color: var(--muted); font-size: 12px; line-height: 1.7; }
.transfer-arrow { display: grid; place-items: center; color: var(--gold); font-size: 26px; }
.module-heading { display: flex; align-items: center; justify-content: space-between; margin-top: 24px; padding-top: 20px; border-top: 1px solid var(--line-soft); }
.module-heading h2 { margin: 0; color: var(--cream); font-size: 18px; font-weight: 500; }
.module-heading p { margin: 6px 0 0; color: var(--muted); font-size: 12px; }
.module-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 16px; }
.module-option { min-width: 0; min-height: 64px; margin: 0; padding: 12px; background: rgba(24, 17, 10, .35); border: 1px solid var(--line-soft); }
.module-option :deep(.el-checkbox__label) { min-width: 0; color: var(--text); }
.module-option span, .module-option small { display: block; }
.module-option small { margin-top: 4px; color: var(--muted); font-size: 10px; white-space: normal; }
.transfer-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; margin-top: 22px; }
.option-field label { display: block; margin-bottom: 9px; color: var(--text-dim); font-size: 12px; }
.option-field .el-select { width: 100%; }
.list-mode-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.list-mode-actions .el-button { min-width: 112px; margin: 0; }
.transfer-footer { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 22px; padding-top: 18px; border-top: 1px solid var(--line-soft); }
.change-badge { margin-left: 6px; color: var(--gold); font-size: 11px; }
.preview-note { margin-bottom: 12px; }
.preview-table { width: 100%; }
.dialog-note { color: var(--text-dim); font-size: 12px; line-height: 1.7; }
@media (max-width: 1000px) {
  .module-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 700px) {
  .transfer-panel, .preview-panel { padding: 14px 10px; }
  .endpoint-grid { grid-template-columns: 1fr; }
  .transfer-arrow { min-height: 24px; transform: rotate(90deg); }
  .module-grid, .transfer-options { grid-template-columns: 1fr; }
  .transfer-footer { align-items: flex-start; flex-direction: column; }
  .transfer-footer > div { width: 100%; display: flex; justify-content: flex-end; }
}
</style>
