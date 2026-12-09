<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { setAuth, type AuthUser } from '../auth'

const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const loading = ref(false)
const error = ref('')

async function submit() {
  if (!username.value.trim() || !password.value) {
    error.value = '请输入账号和密码'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const result = await api.post<{ access_token: string; user: AuthUser }>('/auth/login', {
      username: username.value.trim(),
      password: password.value,
    })
    setAuth(result.access_token, result.user)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.replace(redirect)
  } catch (e: any) {
    error.value = e.message || '登录失败'
  } finally {
    loading.value = false
  }
}

function fill(user: string, pass: string) {
  username.value = user
  password.value = pass
  error.value = ''
}
</script>

<template>
  <div class="login-shell">
    <section class="login-left">
      <div class="login-grid" aria-hidden="true" />
      <div class="login-left-index">01</div>

      <div class="login-brand">
        <div class="brand-mark" />
        <div>
          <div class="brand-name">研选社</div>
          <div class="brand-sub">AI Content System</div>
        </div>
      </div>

      <div class="login-left-main">
        <div class="login-kicker">YANXUAN / SIGN IN / 001</div>
        <h1>把内容<br />变成生意</h1>
        <p>
          面向中小电商商家的 AI 内容生产与运营系统。
          商家、评论、脚本、直播切片与成交数据，在同一张桌上。
        </p>
        <div class="login-left-meta">
          <span>CLARITY</span><span>ORDER</span><span>FUNCTION</span>
        </div>
      </div>

      <div class="login-left-foot">
        <span>三创赛 · 实战赛 AI 电商赛道</span>
        <span>2026 / V0.1.0</span>
      </div>
    </section>

    <section class="login-right">
      <div class="login-form-wrap">
        <div class="login-kicker">Sign In / 登录</div>
        <h2>进入工作台</h2>
        <p class="muted small login-desc">
          使用团队账号登录。当前为演示环境，使用内置演示账号。
        </p>

        <form class="login-form" @submit.prevent="submit">
          <div class="field">
            <label for="username">账号 / Username</label>
            <input
              id="username"
              v-model="username"
              class="input login-input"
              autocomplete="username"
              placeholder="admin"
            />
          </div>
          <div class="field">
            <label for="password">密码 / Password</label>
            <input
              id="password"
              v-model="password"
              type="password"
              class="input login-input"
              autocomplete="current-password"
              placeholder="••••••••"
            />
          </div>

          <div v-if="error" class="login-error">{{ error }}</div>

          <button type="submit" class="btn btn-red login-submit" :disabled="loading">
            {{ loading ? '登录中…' : '登录 →' }}
          </button>
        </form>

        <div class="login-demo">
          <div class="login-kicker">Demo Accounts / 演示账号</div>
          <button type="button" class="login-demo-row" @click="fill('admin', 'yanxuan2026')">
            <span>项目负责人 · 管理员</span>
            <span class="mono">admin / yanxuan2026</span>
          </button>
          <button type="button" class="login-demo-row" @click="fill('operator', 'operator2026')">
            <span>商家运营 · 运营</span>
            <span class="mono">operator / operator2026</span>
          </button>
        </div>
      </div>

      <div class="login-right-foot">
        <span>YANXUAN · AI CONTENT SYSTEM</span>
        <span>2026.12</span>
      </div>
    </section>
  </div>
</template>
