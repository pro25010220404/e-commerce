<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { clearAuth, getStoredUser } from '../auth'

const route = useRoute()
const router = useRouter()
const user = getStoredUser()

function logout() {
  clearAuth()
  router.push('/login')
}

const nav = [
  { index: '01', label: '总览', path: '/' },
  { index: '02', label: '商家', path: '/merchants' },
  { index: '03', label: '评论洞察', path: '/insights' },
  { index: '04', label: '内容工作台', path: '/workbench' },
  { index: '05', label: '直播中控', path: '/live-console' },
  { index: '06', label: '直播切片', path: '/live' },
  { index: '07', label: '周报', path: '/reports' },
  { index: '08', label: '系统设置', path: '/settings' },
]

const currentTitle = computed(() => String(route.meta.title || '总览'))

function isActive(path: string) {
  return path === '/' ? route.path === '/' : route.path === path || route.path.startsWith(`${path}/`)
}
const today = computed(() => {
  const d = new Date()
  const week = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'][d.getDay()]
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}.${pad(d.getMonth() + 1)}.${pad(d.getDate())} / ${week}`
})
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark" />
        <div>
          <div class="brand-name">研选社</div>
          <div class="brand-sub">AI Content System</div>
        </div>
      </div>

      <nav class="nav">
        <router-link v-for="item in nav" :key="item.path" :to="item.path" class="nav-item" :class="{ active: isActive(item.path) }">
          <span class="nav-num">{{ item.index }}</span>
          <span class="nav-label">{{ item.label }}</span>
          <span class="nav-arrow">→</span>
        </router-link>
      </nav>

      <div class="sidebar-foot">
        <div class="sidebar-user">
          <div class="sidebar-line"><span>Signed in</span><span>{{ user?.role || '—' }}</span></div>
          <div class="sidebar-user-name">{{ user?.name || '未登录' }}</div>
          <button class="sidebar-logout" @click="logout">退出登录 →</button>
        </div>
        <div class="sidebar-rule" />
        <div class="sidebar-line"><span>Model</span><span>MOCK / V1</span></div>
        <div class="sidebar-line"><span>Grid</span><span>12 COL</span></div>
        <div class="sidebar-line"><span>Version</span><span>0.1.0</span></div>
        <div class="sidebar-line"><span><i class="status-dot" />AI ONLINE</span><span>LOCAL</span></div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar" :class="{ 'topbar-dark': route.meta.dark }">
        <div class="topbar-left">
          <span class="topbar-title">{{ currentTitle }}</span>
          <span class="topbar-sep" />
          <span class="topbar-meta">YANXUAN / AI CONTENT SYSTEM</span>
        </div>
        <div class="topbar-right">
          <span class="topbar-meta">{{ today }}</span>
          <span class="online-chip"><i class="dot" />AI ONLINE</span>
        </div>
      </header>

      <main class="content">
        <router-view v-slot="{ Component }">
          <component :is="Component" class="fade-up" />
        </router-view>
      </main>
    </div>
  </div>
</template>
