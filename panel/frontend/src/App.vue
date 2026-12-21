<template>
  <el-config-provider :locale="zhCn">
    <div v-if="!auth.loaded || (auth.loading && !auth.user) || auth.loadError" class="boot-screen" role="status" aria-live="polite">
      <div class="boot-card">
        <span v-if="!auth.loadError" class="boot-spinner" aria-hidden="true"></span>
        <strong>{{ auth.loadError ? '面板暂时未能载入' : '正在载入服务器管理面板' }}</strong>
        <p v-if="auth.loadError">{{ auth.loadError }}</p>
        <p v-else>正在连接服务并载入界面资源，请稍候。</p>
        <button v-if="auth.loadError" class="boot-retry" type="button" :disabled="auth.loading" @click="retry">
          {{ auth.loading ? '正在重试…' : '重新连接' }}
        </button>
      </div>
    </div>
    <router-view v-else />
  </el-config-provider>
</template>

<script setup>
import { useRouter } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { useAuthStore } from './store'

const auth = useAuthStore()
const router = useRouter()

async function retry() {
  await auth.fetchMe()
  if (auth.user) await router.replace('/dashboard')
}
</script>
