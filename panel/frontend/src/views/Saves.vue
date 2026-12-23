<template>
  <div class="page saves-page">
    <div class="page-header">
      <div class="page-heading">
        <div class="page-eyebrow">GLOBAL SAVE LIBRARY</div>
        <h1 class="page-title">存档管理</h1>
        <div class="page-desc">{{ viewMode === 'current' ? `共 ${saveStore.clusters.length} 份存档` : `${deletedWorldCount} 个已删除世界 · ${deletedBackups.length} 份保留备份` }}</div>
      </div>
      <div class="page-actions">
        <el-button v-if="viewMode === 'current' && auth.can('saves.manage')" type="primary" @click="openCreate">新建存档</el-button>
        <el-button size="small" @click="refreshAll">刷新列表</el-button>
      </div>
    </div>

    <div class="save-view-switch">
      <el-radio-group v-model="viewMode" size="small">
        <el-radio-button value="current">现有存档</el-radio-button>
        <el-radio-button value="deleted">已删除的世界（{{ deletedWorldCount }}）</el-radio-button>
      </el-radio-group>
    </div>

    <template v-if="viewMode === 'current'">
    <section class="library-panel">
      <div class="section-heading"><h2>存档列表</h2><small>每个存档独立管理</small></div>
      <el-table :data="saveStore.clusters" v-loading="loadingClusters" empty-text="暂无存档" class="save-library-table mobile-cards"
                row-key="dir" highlight-current-row :current-row-key="selectedSaveDir"
                :row-class-name="({ row }) => row.dir === selectedSaveDir ? 'selected-save' : ''"
                @current-change="selectSave">
        <el-table-column width="46" align="center" class-name="save-marker-column">
          <template #default="{ row }"><span class="save-select-marker" :class="{ selected: row.dir === selectedSaveDir }"></span></template>
        </el-table-column>
        <el-table-column label="存档" min-width="230" class-name="save-name-column">
          <template #default="{ row }">
            <div class="save-name-cell">
              <img src="/assets/dstui/icon_mapscroll.png?v=4" alt="" />
              <div><strong>{{ row.name }}</strong><span class="mono">{{ row.dir }}</span><span class="save-mobile-meta">{{ row.has_session ? '已有世界' : '空存档' }} · {{ shardNames(row) }}</span></div>
              <el-tag v-if="row.active" type="success" size="small">当前开服</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="世界数据" width="120" class-name="save-world-column">
          <template #default="{ row }">{{ row.has_session ? '已有世界' : '空存档' }}</template>
        </el-table-column>
        <el-table-column label="分片" min-width="140" class-name="save-shards-column">
          <template #default="{ row }">{{ shardNames(row) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="520" align="right" class-name="save-actions-column">
          <template #default="{ row }">
            <el-button v-if="editorPath" size="small" text @click.stop="editSave(row.dir)">编辑配置</el-button>
            <el-button v-if="!row.active && auth.can('saves.activate')" size="small"
                       :loading="activatingDir === row.dir" @click="activate(row)">设为开服存档</el-button>
            <el-button v-if="auth.can('saves.download')" size="small" text @click="downloadSave(row)">下载</el-button>
            <el-button v-if="auth.can('saves.backup')" size="small" text :loading="backupDir === row.dir"
                       @click="openBackup(row)">备份</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text @click="openUpload(row)">上传替换</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text type="danger" @click="openDelete(row)">删除存档</el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section class="backup-panel">
      <div class="section-heading">
        <h2>面板备份（ZIP）</h2><small>{{ selectedSaveName }} · {{ backups.length }} 份</small>
      </div>
      <p class="backup-note">恢复会替换所选存档，与控制台的 DST 快照回档机制不同。</p>
      <p v-if="!auth.can('saves.download_full')" class="backup-note">当前分组下载的 ZIP 会自动去除服务器 Token 和进服密码，并生成新的分片密钥。</p>
      <p v-if="legacyBackupCount" class="legacy-note">另有 {{ legacyBackupCount }} 份旧备份未记录所属存档，暂时保留显示，可下载或删除，但不能直接恢复。</p>
      <el-table :data="backups" v-loading="loadingBackups" :empty-text="`${selectedSaveName}暂无面板备份`" class="mobile-cards backup-table">
        <el-table-column label="备份文件" min-width="280" class-name="backup-name-column">
          <template #default="{ row }">
            <div class="backup-name"><img src="/assets/dstui/icon_waxpaper.png?v=4" alt="" /><span class="mono">{{ row.name }}</span></div>
          </template>
        </el-table-column>
        <el-table-column label="所属存档" width="150" class-name="backup-cluster-column">
          <template #default="{ row }">{{ backupClusterName(row) }}</template>
        </el-table-column>
        <el-table-column label="大小" width="110" class-name="backup-size-column">
          <template #default="{ row }">{{ fmtSize(row.size) }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="180" class-name="backup-created-column">
          <template #default="{ row }">{{ new Date(row.mtime * 1000).toLocaleString('zh-CN') }}</template>
        </el-table-column>
        <el-table-column label="操作" width="300" align="right" class-name="backup-actions-column">
          <template #default="{ row }">
            <el-button v-if="auth.can('saves.download')" size="small" text @click="downloadBackup(row)">下载</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text @click="openCreate(row)">新建存档</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text type="warning" :disabled="!row.cluster"
                       @click="restore(row)">恢复</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>
    </template>

    <section v-else class="deleted-panel">
      <div class="section-heading">
        <h2>已删除世界保留的备份</h2><small>{{ deletedBackups.length }} 份 ZIP</small>
      </div>
      <p class="backup-note">这里只保留 ZIP 备份，原存档目录已经删除。可直接从备份创建独立存档，不影响当前开服。</p>
      <el-table :data="deletedBackups" v-loading="loadingDeleted" empty-text="没有已删除世界的备份" class="mobile-cards backup-table deleted-backup-table">
        <el-table-column label="备份文件" min-width="280" class-name="backup-name-column">
          <template #default="{ row }">
            <div class="backup-name"><img src="/assets/dstui/icon_waxpaper.png?v=4" alt="" /><span class="mono">{{ row.name }}</span></div>
          </template>
        </el-table-column>
        <el-table-column label="原存档" min-width="170" class-name="backup-cluster-column">
          <template #default="{ row }">
            <div class="deleted-save-name"><strong>{{ row.cluster_name }}</strong><span class="mono">{{ row.cluster }}</span></div>
          </template>
        </el-table-column>
        <el-table-column label="大小" width="110" class-name="backup-size-column">
          <template #default="{ row }">{{ fmtSize(row.size) }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="180" class-name="backup-created-column">
          <template #default="{ row }">{{ new Date(row.mtime * 1000).toLocaleString('zh-CN') }}</template>
        </el-table-column>
        <el-table-column label="操作" width="250" align="right" class-name="backup-actions-column">
          <template #default="{ row }">
            <el-button v-if="auth.can('saves.download')" size="small" text @click="downloadBackup(row)">下载</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text type="primary" @click="openCreate(row)">从备份新建</el-button>
            <el-button v-if="auth.can('saves.manage')" size="small" text type="danger" @click="remove(row)">彻底删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <el-dialog v-model="backupDialog" :title="`备份：${backupTarget?.name || ''}`" width="460px" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="doBackup">
        <el-form-item label="备份名称（可选）">
          <el-input v-model="backupLabel" placeholder="留空则使用默认命名规则" maxlength="64" autofocus />
        </el-form-item>
      </el-form>
      <div class="dialog-note">默认命名：{{ backupTarget?.dir }}_时间_manual.zip。自定义名称也会保留所属存档。</div>
      <template #footer>
        <el-button @click="backupDialog = false">取消</el-button>
        <el-button type="primary" :loading="!!backupDir" @click="doBackup">创建备份</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="createDialog" title="新建存档" width="540px" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="createSave(false)">
        <el-form-item label="创建方式">
          <el-radio-group v-model="createForm.source" :disabled="creating">
            <el-radio-button value="empty">空存档</el-radio-button>
            <el-radio-button value="backup">从备份新建</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="createForm.source === 'backup'" label="备份来源" required>
          <el-select v-model="createForm.backup" filterable :loading="loadingCreateBackups" style="width: 100%"
                     placeholder="选择现有存档或已删除世界的备份" no-data-text="暂无可用备份">
            <el-option v-for="row in createBackups" :key="row.name" :value="row.name" :label="backupOptionLabel(row)">
              <div class="backup-option"><span>{{ backupOptionLabel(row) }}</span><small>{{ row.cluster_exists ? '现有存档' : (row.cluster ? '已删除世界' : '历史备份') }}</small></div>
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="新存档名称">
          <el-input v-model="createForm.name" placeholder="例如：冬日小队" maxlength="64" autofocus />
        </el-form-item>
        <el-form-item label="目录名（可选）">
          <el-input v-model="createForm.dir" placeholder="留空自动生成；字母、数字、_、-" maxlength="64" />
        </el-form-item>
      </el-form>
      <div class="dialog-note">{{ createForm.source === 'backup'
        ? '备份中的世界进度与配置会复制到独立的新存档，并应用上方的新名称；原存档、备份和当前开服目标均不受影响。'
        : '只创建独立的空存档，不影响当前开服。创建后可直接上传 ZIP。' }}</div>
      <template #footer>
        <el-button @click="createDialog = false">取消</el-button>
        <el-button v-if="createForm.source === 'empty'" :loading="creating" @click="createSave(true)">创建并上传 ZIP</el-button>
        <el-button type="primary" :loading="creating" :disabled="createForm.source === 'backup' && !createForm.backup" @click="createSave(false)">
          {{ createForm.source === 'backup' ? '从备份创建' : (editorPath ? '创建并配置' : '创建空存档') }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog destroy-on-close v-model="uploadDialog" :title="`上传替换：${uploadTarget?.name || ''} · ${uploadTarget?.dir || ''}`" width="500px" :close-on-click-modal="false">
      <el-alert type="warning" :closable="false" class="upload-alert"
                :title="`ZIP 内容将替换「${uploadTarget?.name}」，替换前会自动备份。${uploadTarget?.active ? '若该存档正在运行，请先停止服务器。' : ''}`" />
      <el-upload :key="uploadKey" drag :auto-upload="false" :limit="1" accept=".zip"
                 :on-change="f => uploadFile = f.raw" :on-remove="() => uploadFile = null">
        <div>将存档 ZIP 放在这里，或 <em>点击选择</em></div>
      </el-upload>
      <el-checkbox v-model="keepToken" class="keep-token">保留目标存档的服务器 Token</el-checkbox>
      <template #footer>
        <el-button @click="uploadDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!uploadFile" :loading="uploading" @click="doUpload">上传并替换</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="lastSaveDialog" title="无法删除最后一个存档" width="520px" :close-on-click-modal="false">
      <el-alert type="warning" :closable="false" class="last-save-alert"
                :title="`「${lastSaveTarget?.name || ''}」是当前唯一的存档`"
                description="面板必须保留一个开服存档。要移除这个存档，必须先新建另一个存档。" />
      <p class="last-save-intro">请按以下步骤操作：</p>
      <ol class="last-save-steps">
        <li>新建一个存档，并按需上传原有 ZIP 备份。</li>
        <li>如果服务器正在运行，请先停止服务器。</li>
        <li>返回存档列表，再删除「{{ lastSaveTarget?.name || '' }}」。删除后，新存档会自动成为开服存档。</li>
      </ol>
      <template #footer>
        <el-button @click="lastSaveDialog = false">知道了</el-button>
        <el-button type="primary" @click="createBeforeLastDelete">新建存档</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="deleteDialog" :title="`永久删除：${deleteTarget?.name || ''}`" width="500px" :close-on-click-modal="false">
      <el-alert type="error" :closable="false" class="delete-save-alert"
                title="主存档目录将被永久删除，此操作不可撤销"
                description="角色、世界进度、模组配置和服务器凭证都会随主存档一起删除。" />
      <p v-if="deleteActiveHint" class="delete-active-hint">{{ deleteActiveHint }}</p>
      <p v-if="deleteBlockReason" class="delete-block-reason">{{ deleteBlockReason }}</p>
      <el-checkbox v-model="deleteBackups" :disabled="!!deleteBlockReason" class="delete-backups-option">
        同时删除该存档的全部 ZIP 备份
      </el-checkbox>
      <p class="dialog-note">{{ deleteBackups ? '所有备份也会永久删除，不会进入“已删除的世界”。' : '不勾选时，备份会保留在“已删除的世界”中，仍可下载或单独删除。' }}</p>
      <el-form label-position="top" @submit.prevent="deleteSave">
        <el-form-item :label="`输入目录名 ${deleteTarget?.dir || ''} 以确认`">
          <el-input v-model="deleteConfirm" autocomplete="off" :disabled="!!deleteBlockReason" @keyup.enter="deleteSave" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="deleteDialog = false">取消</el-button>
        <el-button type="danger" :disabled="!canDeleteTarget" :loading="deleting" @click="deleteSave">永久删除存档</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, downloadUrl } from '../api'


import { useRouter } from 'vue-router'
import { useAuthStore } from '../store'
import { useSaveStore } from '../saveStore'
import { useRestartStore } from '../restartStore'

const router = useRouter()
const auth = useAuthStore()
const saveStore = useSaveStore()
const restartStore = useRestartStore()
const loadingClusters = ref(false)
const loadingBackups = ref(false)
const activatingDir = ref('')
const backupDir = ref('')
const backups = ref([])
const selectedSaveDir = ref('')
const backupDialog = ref(false)
const backupTarget = ref(null)
const backupLabel = ref('')
const createDialog = ref(false)
const creating = ref(false)
const createForm = reactive({ name: '', dir: '', source: 'empty', backup: '' })
const createBackups = ref([])
const loadingCreateBackups = ref(false)
const uploadDialog = ref(false)
const uploadTarget = ref(null)
const uploadKey = ref(0)
const uploadFile = ref(null)
const editorPath = computed(() => auth.can('world.view') ? '/world' :
  auth.can('settings.view') ? '/settings' : auth.can('mods.view') ? '/mods' : '')

function editSave(dir) {
  saveStore.setWorking(dir)
  router.push(editorPath.value)
}
const keepToken = ref(true)
const uploading = ref(false)
const viewMode = ref('current')
const deletedBackups = ref([])
const loadingDeleted = ref(false)
const deleteDialog = ref(false)
const lastSaveDialog = ref(false)
const lastSaveTarget = ref(null)
const deleteTarget = ref(null)
const deleteBackups = ref(false)
const deleteConfirm = ref('')
const deleting = ref(false)

function shardNames(row) {
  return row.shards.map(shard => ({ Master: '森林', Caves: '洞穴' }[shard] || shard)).join(' + ')
}

function fmtSize(size) {
  if (size >= 1048576) return (size / 1048576).toFixed(1) + ' MB'
  return Math.round(size / 1024) + ' KB'
}

function backupClusterName(row) {
  return saveStore.clusters.find(c => c.dir === row.cluster)?.name || row.cluster_name || row.cluster || '未记录存档'
}

const selectedSaveName = computed(() =>
  saveStore.clusters.find(c => c.dir === selectedSaveDir.value)?.name || '未选择存档')
const legacyBackupCount = computed(() => backups.value.filter(row => !row.cluster).length)
const deletedWorldCount = computed(() => new Set(deletedBackups.value.map(row => row.cluster)).size)
const nextActiveCluster = computed(() =>
  saveStore.clusters.find(row => row.dir !== deleteTarget.value?.dir) || null)
const deleteBlockReason = computed(() => {
  if (deleteTarget.value?.active && !nextActiveCluster.value) return '这是唯一的开服存档，请先新建另一个存档再删除。'
  return ''
})
const deleteActiveHint = computed(() => {
  if (!deleteTarget.value?.active || !nextActiveCluster.value) return ''
  return `这是当前开服存档，服务器必须处于停止状态。删除后将自动切换为「${nextActiveCluster.value.name}」。`
})
const canDeleteTarget = computed(() =>
  !!deleteTarget.value && !deleteBlockReason.value && deleteConfirm.value === deleteTarget.value.dir && !deleting.value)

function selectSave(row) {
  if (!row) return
  selectedSaveDir.value = row.dir
  loadBackups()
}

let backupRequest = 0
async function loadBackups() {
  const request = ++backupRequest
  backups.value = []
  if (!selectedSaveDir.value) return
  loadingBackups.value = true
  try {
    const data = await api(`/saves/backups?cluster=${encodeURIComponent(selectedSaveDir.value)}`)
    if (request !== backupRequest) return
    backups.value = data.backups.filter(row => row.cluster === selectedSaveDir.value || !row.cluster)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    if (request === backupRequest) loadingBackups.value = false
  }
}

async function loadDeletedBackups() {
  loadingDeleted.value = true
  try {
    deletedBackups.value = (await api('/saves/backups?deleted=true')).backups
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingDeleted.value = false
  }
}

async function refreshAll() {
  loadingClusters.value = true
  try {
    await saveStore.refresh()
    if (!saveStore.clusters.some(c => c.dir === selectedSaveDir.value)) {
      selectedSaveDir.value = saveStore.activeDir || saveStore.clusters[0]?.dir || ''
    }
    await Promise.all([loadBackups(), loadDeletedBackups()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingClusters.value = false
  }
}

async function activate(row) {
  activatingDir.value = row.dir
  try {
    await saveStore.activate(row.dir)
    selectedSaveDir.value = row.dir
    await loadBackups()
    ElMessage.success(`已将「${row.name}」设为开服存档，启动后生效`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    activatingDir.value = ''
  }
}

function downloadSave(row) {
  window.open(downloadUrl(`/saves/download?cluster=${encodeURIComponent(row.dir)}`), '_blank')
}

function downloadBackup(row) {
  window.open(downloadUrl(`/saves/backups/${encodeURIComponent(row.name)}/download`), '_blank')
}

function openBackup(row) {
  backupTarget.value = row
  backupLabel.value = ''
  backupDialog.value = true
}

async function doBackup() {
  if (!backupTarget.value) return
  backupDir.value = backupTarget.value.dir
  try {
    const label = backupLabel.value.trim() || 'manual'
    await api(`/saves/backup-now?cluster=${encodeURIComponent(backupTarget.value.dir)}&label=${encodeURIComponent(label)}`, { method: 'POST' })
    ElMessage.success(`「${backupTarget.value.name}」备份完成`)
    backupDialog.value = false
    selectedSaveDir.value = backupTarget.value.dir
    await loadBackups()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    backupDir.value = ''
  }
}

function backupOptionLabel(row) {
  const owner = row.cluster_name || row.cluster || '未记录存档'
  const created = new Date(row.mtime * 1000).toLocaleString('zh-CN')
  return `${owner} · ${created} · ${row.name}`
}

async function loadCreateBackups() {
  loadingCreateBackups.value = true
  try {
    createBackups.value = (await api('/saves/backups?all=true')).backups
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingCreateBackups.value = false
  }
}

function openCreate(backup = null) {
  createForm.name = createForm.dir = ''
  createForm.source = backup ? 'backup' : 'empty'
  createForm.backup = backup?.name || ''
  createDialog.value = true
  loadCreateBackups()
}

async function createSave(upload = false) {
  if (creating.value) return
  if (!createForm.name.trim()) return ElMessage.warning('请输入存档名称')
  if (createForm.source === 'backup' && !createForm.backup) return ElMessage.warning('请选择备份来源')
  creating.value = true
  try {
    const result = await api('/cluster/create', {
      method: 'POST', body: {
        name: createForm.name.trim(), dir: createForm.dir.trim() || null,
        backup: createForm.source === 'backup' ? createForm.backup : null,
      },
    })
    restartStore.refresh().catch(() => {})
    createDialog.value = false
    await saveStore.refresh()
    viewMode.value = 'current'
    selectedSaveDir.value = result.dir
    await loadBackups()
    saveStore.setWorking(result.dir)
    ElMessage.success(result.from_backup ? '已从备份创建并选为编辑存档，开服存档不变' : '已创建并选为编辑存档，开服存档不变')
    if (upload) openUpload({ dir: result.dir, name: result.name, active: false })
    else if (editorPath.value) editSave(result.dir)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    creating.value = false
  }
}

function openUpload(row) {
  uploadKey.value++
  uploadTarget.value = row
  uploadFile.value = null
  keepToken.value = true
  uploadDialog.value = true
}

async function doUpload() {
  if (!uploadFile.value || !uploadTarget.value) return
  uploading.value = true
  try {
    const form = new FormData()
    form.append('file', uploadFile.value)
    form.append('keep_token', keepToken.value)
    form.append('cluster', uploadTarget.value.dir)
    const result = await api('/saves/upload', { method: 'POST', formData: form })
    restartStore.refresh().catch(() => {})
    ElMessage.success(result.message)
    uploadDialog.value = false
    await refreshAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    uploading.value = false
  }
}

function openDelete(row) {
  const isLastSave = row.active && !saveStore.clusters.some(cluster => cluster.dir !== row.dir)
  if (isLastSave) {
    lastSaveTarget.value = row
    lastSaveDialog.value = true
    return
  }
  deleteTarget.value = row
  deleteBackups.value = false
  deleteConfirm.value = ''
  deleteDialog.value = true
}

function createBeforeLastDelete() {
  lastSaveDialog.value = false
  openCreate()
}

async function deleteSave() {
  if (!canDeleteTarget.value) return
  deleting.value = true
  try {
    const result = await api(`/saves/cluster/${encodeURIComponent(deleteTarget.value.dir)}?delete_backups=${deleteBackups.value}`, { method: 'DELETE' })
    restartStore.refresh().catch(() => {})
    deleteDialog.value = false
    if (result.failed_backups?.length) ElMessage.warning(result.message)
    else ElMessage.success(result.message)
    await refreshAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deleting.value = false
  }
}

function restore(row) {
  const source = backupClusterName(row)
  ElMessageBox.confirm(
    `将用这份备份替换「${source}」当前的内容，替换前会自动备份。该存档若正在开服，需要先停止。确定恢复？`,
    '恢复备份', { type: 'warning', confirmButtonText: '恢复' })
    .then(async () => {
      try {
        const result = await api('/saves/restore', {
          method: 'POST', body: { name: row.name, cluster: row.cluster },
        })
        restartStore.refresh().catch(() => {})
        ElMessage.success(result.message)
        await refreshAll()
      } catch (e) { ElMessage.error(e.message) }
    }).catch(() => {})
}

function remove(row) {
  ElMessageBox.confirm(`确定删除备份「${row.name}」？删除后不可恢复。`, '删除备份', { type: 'error' })
    .then(async () => {
      try {
        await api(`/saves/backups/${encodeURIComponent(row.name)}`, { method: 'DELETE' })
        ElMessage.success('备份已彻底删除')
        await Promise.all([loadBackups(), loadDeletedBackups()])
      } catch (e) { ElMessage.error(e.message) }
    }).catch(() => {})
}

onMounted(refreshAll)
</script>

<style scoped>
.save-view-switch { margin-bottom: 18px; }
.library-panel, .backup-panel, .deleted-panel { padding: 20px; background: rgba(29, 20, 12, .35); border: 1px solid var(--line-soft); }
.backup-panel { margin-top: 20px; }
.save-name-cell { display: flex; align-items: center; gap: 11px; }
.save-name-cell > img { width: 34px; height: 34px; flex-shrink: 0; object-fit: contain; }
.save-name-cell > div { min-width: 0; }
.save-name-cell strong { display: block; color: var(--cream); font-weight: 500; }
.save-name-cell > div > span { display: block; margin-top: 3px; color: var(--muted); font-size: 11px; }
.save-name-cell .save-mobile-meta { display: none; }
.save-name-cell .el-tag { margin-left: auto; flex-shrink: 0; }
.save-select-marker { width: 13px; height: 13px; display: block; margin: auto; border: 1px solid var(--line); border-radius: 50%; }
.save-select-marker.selected { background: var(--gold); border: 3px solid var(--gold-bright); box-shadow: 0 0 0 1px var(--gold); }
.save-library-table :deep(.el-table__row) { cursor: pointer; }
.save-library-table :deep(.selected-save > td.el-table__cell) { background: rgba(224, 189, 113, .12) !important; }
.backup-note { margin: -4px 0 14px; color: var(--muted); font-size: 12px; }
.legacy-note { margin: -6px 0 14px; color: var(--gold); font-size: 12px; }
.backup-name { display: flex; align-items: center; gap: 10px; }
.backup-name img { width: 26px; height: 26px; object-fit: contain; }
.backup-name span { overflow: hidden; text-overflow: ellipsis; }
.dialog-note { color: var(--text-dim); font-size: 13px; line-height: 1.7; }
.backup-option { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.backup-option > span { overflow: hidden; text-overflow: ellipsis; }
.backup-option > small { flex-shrink: 0; color: var(--muted); }
.upload-alert, .delete-save-alert, .last-save-alert { margin-bottom: 14px; }
.last-save-intro { margin: 18px 0 8px; color: var(--text); }
.last-save-steps { margin: 0; padding-left: 22px; color: var(--text-dim); line-height: 1.8; }
.last-save-steps li + li { margin-top: 6px; }
.keep-token { margin-top: 14px; }
.deleted-save-name strong, .deleted-save-name span { display: block; }
.deleted-save-name strong { color: var(--cream); font-weight: 500; }
.deleted-save-name span { margin-top: 3px; color: var(--muted); font-size: 11px; }
.delete-active-hint, .delete-block-reason { line-height: 1.7; }
.delete-active-hint { color: var(--gold-bright); }
.delete-block-reason { color: #e6a694; }
.delete-backups-option { margin: 18px 0 8px; }
@media (max-width: 760px) {
  .save-view-switch .el-radio-group { width: 100%; }
  .save-view-switch .el-radio-button { flex: 1; }
  .save-view-switch .el-radio-button__inner { width: 100%; min-width: 0; padding-inline: 10px; }
  .library-panel, .backup-panel, .deleted-panel { padding: 12px 8px; }
  .save-library-table :deep(.el-table__row) { grid-template-columns: 34px minmax(0, 1fr); border-bottom: 1px solid var(--line-soft); }
  .save-library-table :deep(.el-table__row:last-child) { border-bottom: 0; }
  .save-library-table :deep(.save-marker-column) { grid-column: 1; grid-row: 1; align-self: center; }
  .save-library-table :deep(.save-name-column) { grid-column: 2; grid-row: 1; }
  .save-library-table :deep(.save-world-column), .save-library-table :deep(.save-shards-column) { display: none; }
  .save-library-table :deep(.save-actions-column) { grid-column: 1 / -1; }
  .save-library-table :deep(.save-actions-column .cell) { display: flex; align-items: center; gap: 4px 7px; flex-wrap: wrap; }
  .save-library-table :deep(.save-actions-column .el-button) { margin: 0; }
  .save-name-cell { flex-wrap: wrap; }
  .save-name-cell > div { flex: 1; min-width: 130px; }
  .save-name-cell .save-mobile-meta { display: block; font-size: 12px; }
  .save-name-cell .el-tag { margin-left: 0; }
  .backup-table :deep(.el-table__row) { grid-template-columns: minmax(0, 1fr) auto; border-bottom: 1px solid var(--line-soft); }
  .backup-table :deep(.el-table__row:last-child) { border-bottom: 0; }
  .backup-table :deep(.backup-name-column), .backup-table :deep(.backup-created-column),
  .backup-table :deep(.backup-actions-column) { grid-column: 1 / -1; }
  .backup-table :deep(.backup-cluster-column) { grid-column: 1; }
  .backup-table :deep(.backup-size-column) { grid-column: 2; text-align: right; }
  .backup-table :deep(.backup-created-column) { color: var(--muted); font-size: 12px; }
  .backup-table :deep(.backup-created-column .cell)::before { content: '创建于 '; }
  .backup-table :deep(.backup-actions-column .cell) { display: flex; gap: 6px; flex-wrap: wrap; }
  .backup-table :deep(.backup-actions-column .el-button) { margin: 0; }
  .backup-name span { overflow-wrap: anywhere; text-overflow: clip; }
}
</style>
