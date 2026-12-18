<template>
  <div class="login-bg">
    <el-card class="login-card" shadow="never">
      <div class="login-logo"><img src="/assets/header.jpg" alt="Don't Starve Together" /></div>
      <div class="login-title">服 务 器 管 理</div>
      <template v-if="!forceChange">
        <el-form label-position="top" @submit.prevent="doLogin">
          <el-form-item label="账户">
            <el-input v-model="username" placeholder="输入用户名" size="large" autofocus>
              <template #prefix><el-icon><User /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="password" type="password" placeholder="输入密码" size="large" show-password @keyup.enter="doLogin">
              <template #prefix><el-icon><Lock /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-button type="primary" size="large" :loading="loading" @click="doLogin">登录</el-button>
        </el-form>
      </template>
      <template v-else>
        <el-alert type="warning" :closable="false" title="首次登录需要修改初始密码" style="margin-bottom: 16px" />
        <el-form label-position="top" @submit.prevent="doChange">
          <el-form-item label="初始密码"><el-input v-model="oldPw" type="password" placeholder="输入初始密码" size="large" show-password /></el-form-item>
          <el-form-item label="新密码"><el-input v-model="newPw" type="password" placeholder="至少 8 位" size="large" show-password /></el-form-item>
          <el-form-item label="确认新密码"><el-input v-model="newPw2" type="password" placeholder="再次输入新密码" size="large" show-password @keyup.enter="doChange" /></el-form-item>
          <el-button type="primary" size="large" :loading="loading" @click="doChange">修改并进入</el-button>
        </el-form>
      </template>
    </el-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import { useAuthStore } from '../store'
import { api } from '../api'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const username = ref('')
const password = ref('')
const loading = ref(false)
const forceChange = ref(route.query.force_change === '1')
const oldPw = ref('')
const newPw = ref('')
const newPw2 = ref('')

async function doLogin() {
  if (!username.value || !password.value) return ElMessage.warning('请输入用户名和密码')
  loading.value = true
  try {
    await auth.login(username.value, password.value)
    if (auth.user.must_change_password) {
      oldPw.value = password.value
      forceChange.value = true
    } else {
      router.push('/dashboard')
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function doChange() {
  if (newPw.value.length < 8) return ElMessage.warning('新密码至少 8 位')
  if (newPw.value !== newPw2.value) return ElMessage.warning('两次输入不一致')
  loading.value = true
  try {
    await api('/auth/change_password', { method: 'POST', body: { old_password: oldPw.value, new_password: newPw.value } })
    await auth.fetchMe()
    ElMessage.success('密码修改成功')
    router.push('/dashboard')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}
</script>
