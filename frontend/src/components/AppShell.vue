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
  { index: '01', label: '总览', path: '/', icon: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z' },
  { index: '02', label: '商家', path: '/merchants', icon: 'M3 9l1.6-4.5h14.8L21 9M4.5 9v11h15V9M9.5 20v-6h5v6' },
  { index: '03', label: '评论洞察', path: '/insights', icon: 'M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2V11.5a8.5 8.5 0 1 1 19 0zM8 10h8M8 14h5' },
  { index: '04', label: '内容工作台', path: '/workbench', icon: 'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z' },
  { index: '05', label: '直播中控', path: '/live-console', icon: 'M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM7.1 7.1a7 7 0 0 0 0 9.8M16.9 16.9a7 7 0 0 0 0-9.8M4.2 4.2a11 11 0 0 0 0 15.6M19.8 19.8a11 11 0 0 0 0-15.6' },
  { index: '06', label: '直播切片', path: '/live', icon: 'M3 5h18v14H3zM7 5v14M17 5v14M3 10h4M3 14h4M17 10h4M17 14h4' },
  { index: '07', label: '周报', path: '/reports', icon: 'M4 20V10M10 20V4M16 20v-7M22 20H2' },
  { index: '08', label: '系统设置', path: '/settings', icon: 'M4 6h16M4 12h16M4 18h16M8 4v4M16 10v4M11 16v4' },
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
  <div class="app-shell" :class="{ 'shell-dark': route.meta.dark, 'shell-live': route.meta.live }">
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
          <span class="nav-icon">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
          </span>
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
          <span class="user-chip">
            <span class="user-avatar">{{ (user?.name || '研').slice(0, 1) }}</span>
            <span>{{ user?.name || '未登录' }}</span>
          </span>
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
