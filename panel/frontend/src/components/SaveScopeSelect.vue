<template>
  <div v-if="saveStore.loaded" class="config-scope-select">
    <span>配置存档</span>
    <el-select v-model="workingDir" title="选择要编辑的存档；开服切换在存档管理页进行">
      <el-option v-for="c in saveStore.clusters" :key="c.dir" :value="c.dir" :label="c.name">
        <span>{{ c.name }}</span>
        <span v-if="c.active" class="option-status">当前开服</span>
      </el-option>
    </el-select>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useSaveStore } from '../saveStore'

const saveStore = useSaveStore()
const workingDir = computed({
  get: () => saveStore.working,
  set: value => saveStore.setWorking(value),
})
</script>

<style scoped>
.config-scope-select { min-width: 250px; display: flex; align-items: center; gap: 9px; }
.config-scope-select > span { color: var(--text-dim); font-size: 12px; white-space: nowrap; }
.config-scope-select .el-select { flex: 1; }
@media (max-width: 680px) {
  .config-scope-select { width: 100%; min-width: 0; }
}
</style>
