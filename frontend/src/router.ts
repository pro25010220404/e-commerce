import { createRouter, createWebHistory } from 'vue-router'
import { isLoggedIn } from './auth'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/login', name: 'login', component: () => import('./views/LoginView.vue'), meta: { title: '登录', public: true } },
    { path: '/', name: 'dashboard', component: () => import('./views/DashboardView.vue'), meta: { title: '总览' } },
    { path: '/merchants', name: 'merchants', component: () => import('./views/MerchantsView.vue'), meta: { title: '商家' } },
    { path: '/merchants/:id', name: 'merchant-detail', component: () => import('./views/MerchantDetailView.vue'), meta: { title: '商家详情' } },
    { path: '/insights', name: 'insights', component: () => import('./views/InsightsView.vue'), meta: { title: '评论洞察' } },
    { path: '/workbench', name: 'workbench', component: () => import('./views/WorkbenchView.vue'), meta: { title: '内容工作台' } },
    { path: '/live-console', name: 'live-console', component: () => import('./views/LiveConsoleView.vue'), meta: { title: '直播中控', dark: true } },
    { path: '/live', name: 'live', component: () => import('./views/LiveView.vue'), meta: { title: '直播切片' } },
    { path: '/reports', name: 'reports', component: () => import('./views/ReportsView.vue'), meta: { title: '周报' } },
    { path: '/settings', name: 'settings', component: () => import('./views/SettingsView.vue'), meta: { title: '系统设置' } },
  ],
})

router.beforeEach((to) => {
  const logged = isLoggedIn()
  if (!to.meta.public && !logged) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.path === '/login' && logged) {
    return { path: '/' }
  }
})

router.afterEach((to) => {
  document.title = `${String(to.meta.title || '工作台')} · 研选社`
})

export default router
