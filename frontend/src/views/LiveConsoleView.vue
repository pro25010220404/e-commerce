<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../api'
import type { LiveSession, Product } from '../types'

interface TimelineSegment {
  start_s: number
  end_s: number
  label: string
  goal: string
  script: string
}

interface ConsoleData {
  session: LiveSession & { merchant_name?: string }
  metrics: {
    online: number
    avg_stay_s: number
    clicks: number
    orders: number
    gmv: number
    violations: number
    elapsed_s: number
  }
  current_product: (Product & { state: string; sold: number }) | null
  next_products: (Product & { state: string; sold: number })[]
  alerts: { level: string; text: string; time: string }[]
  timeline: TimelineSegment[]
}

const data = ref<ConsoleData | null>(null)
const loading = ref(true)
const error = ref('')
const elapsed = ref(0)
let timer: number | undefined

function formatClock(seconds: number) {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = seconds % 60
  return [h, m, s].map((n) => String(n).padStart(2, '0')).join(':')
}

function shortClock(seconds: number) {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function segmentClock(seconds: number) {
  return formatClock(seconds).slice(0, 5)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const sessions = await api.get<LiveSession[]>('/live/sessions')
    if (!sessions.length) {
      error.value = '暂无直播场次'
      return
    }
    data.value = await api.get<ConsoleData>(`/live/sessions/${sessions[0].id}/console`)
    elapsed.value = data.value.metrics.elapsed_s
    if (timer) window.clearInterval(timer)
    timer = window.setInterval(() => {
      elapsed.value += 1
    }, 1000)
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})

const timeline = computed(() => data.value?.timeline || [])

const currentIndex = computed(() => {
  const rows = timeline.value
  if (!rows.length) return -1
  const idx = rows.findIndex((row) => elapsed.value >= row.start_s && elapsed.value < row.end_s)
  return idx >= 0 ? idx : rows.length - 1
})

const currentSegment = computed(() => timeline.value[currentIndex.value] || null)
const nextSegment = computed(() => timeline.value[currentIndex.value + 1] || null)

const remaining = computed(() => {
  const seg = currentSegment.value
  if (!seg) return '—'
  return shortClock(Math.max(0, seg.end_s - elapsed.value))
})

const segmentProgress = computed(() => {
  const seg = currentSegment.value
  if (!seg) return 0
  return Math.min(100, Math.max(0, ((elapsed.value - seg.start_s) / (seg.end_s - seg.start_s)) * 100))
})
</script>

<template>
  <div class="prompter-page">
    <div v-if="loading" class="prompter-loading">CONNECTING TO LIVE ROOM…</div>
    <div v-else-if="error" class="prompter-empty">{{ error }}</div>

    <template v-else-if="data">
      <div class="on-air-line" />

      <header class="prompter-bar">
        <span class="live-badge"><i class="live-dot" />LIVE</span>
        <div class="prompter-title">
          <div class="kicker">{{ data.session.merchant_name }} / 直播提词器</div>
          <h1>{{ data.session.title }}</h1>
        </div>
        <div class="prompter-clock">
          <span>已播</span>
          <strong>{{ formatClock(elapsed) }}</strong>
        </div>
        <div class="prompter-actions">
          <button class="ghost-btn">切下一件 →</button>
          <button class="end-btn">结束直播</button>
        </div>
      </header>

      <div v-if="data.alerts.length" class="alert-band">
        <div class="alert-title">系统提醒</div>
        <div class="alert-items">
          <div v-for="alert in data.alerts" :key="alert.text" class="alert-item" :class="alert.level">
            <span class="alert-dot" />
            <span class="alert-text">{{ alert.text }}</span>
            <span class="alert-time">{{ alert.time }}</span>
          </div>
        </div>
      </div>

      <main class="prompter-grid">
        <section class="script-column">
          <article v-if="currentSegment" class="script-card">
            <div class="script-head">
              <span class="kicker accent">现在该说什么</span>
              <span class="script-time">
                {{ segmentClock(currentSegment.start_s) }}–{{ segmentClock(currentSegment.end_s) }} · 本段还剩 {{ remaining }}
              </span>
            </div>
            <h2>{{ currentSegment.label }}</h2>
            <p class="script-text">{{ currentSegment.script }}</p>
            <div class="script-goal"><span>本段目标</span>{{ currentSegment.goal }}</div>
            <div class="progress"><span :style="{ width: `${segmentProgress}%` }" /></div>
          </article>

          <article v-if="nextSegment" class="next-card">
            <div class="script-head">
              <span class="kicker">下一段</span>
              <span class="script-time">{{ segmentClock(nextSegment.start_s) }}–{{ segmentClock(nextSegment.end_s) }}</span>
            </div>
            <h3>{{ nextSegment.label }}</h3>
            <p class="next-text">{{ nextSegment.script }}</p>
          </article>
        </section>

        <aside class="product-column">
          <article v-if="data.current_product" class="product-card">
            <span class="kicker">当前商品 · 卖点</span>
            <h2>{{ data.current_product.name }}</h2>
            <div class="price">¥{{ data.current_product.price }}</div>
            <div class="product-meta">
              <span>库存 {{ data.current_product.stock }}</span>
              <span>已售 {{ data.current_product.sold }}</span>
              <span>佣金 {{ Math.round((data.current_product.commission_rate || 0) * 100) }}%</span>
            </div>
            <ul class="points">
              <li v-for="(point, i) in data.current_product.selling_points" :key="point">
                <span>{{ String(i + 1).padStart(2, '0') }}</span>
                {{ point }}
              </li>
            </ul>
          </article>

          <article class="next-products">
            <span class="kicker">接着讲</span>
            <div class="next-list">
              <span v-for="p in data.next_products" :key="p.id" class="next-chip">{{ p.name }}</span>
            </div>
          </article>
        </aside>
      </main>
    </template>
  </div>
</template>

<style scoped>
.prompter-page {
  --accent: #e4572e;
  --accent-dark: #b83f1c;
  --accent-soft: #fff4ef;
  --ink: #141414;
  --muted: #6b6b6b;
  --line: #e7e2d8;
  --canvas: #f4f1ea;
  --surface: #ffffff;
  margin: -32px -36px -72px;
  padding: 0 0 64px;
  min-height: calc(100vh - 58px);
  background: var(--canvas);
  color: var(--ink);
}

.prompter-loading,
.prompter-empty {
  padding: 80px 0;
  text-align: center;
  font-family: var(--mono);
  font-size: 12px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
}

.on-air-line {
  height: 6px;
  background: var(--accent);
}

/* ---------- Top bar ---------- */

.prompter-bar {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  padding: 18px 36px;
  background: var(--surface);
  border-bottom: 1px solid var(--line);
}

.live-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: var(--accent);
  color: #fff;
  padding: 8px 12px;
  font-family: var(--mono);
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.live-dot {
  width: 8px;
  height: 8px;
  background: #fff;
  animation: pulse 1.2s steps(2, start) infinite;
}

@keyframes pulse {
  50% { opacity: 0.2; }
}

.prompter-title {
  flex: 1;
  min-width: 0;
}

.kicker {
  display: inline-block;
  font-family: var(--mono);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--muted);
}

.kicker.accent {
  color: var(--accent-dark);
}

.prompter-title h1 {
  margin: 3px 0 0;
  font-size: 22px;
  line-height: 1.2;
  letter-spacing: -0.02em;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.prompter-clock {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-left: 18px;
  border-left: 1px solid var(--line);
}

.prompter-clock span {
  font-family: var(--mono);
  font-size: 11px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
}

.prompter-clock strong {
  font-family: var(--mono);
  font-size: 22px;
  letter-spacing: 0.02em;
  font-weight: 600;
}

.prompter-actions {
  display: flex;
  gap: 8px;
}

.ghost-btn,
.end-btn {
  padding: 9px 14px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink);
  font-size: 13px;
  font-weight: 600;
}

.ghost-btn:hover {
  border-color: var(--line);
  background: #f7f5f0;
}

.end-btn {
  border-color: #f0c4bb;
  color: var(--accent-dark);
}

.end-btn:hover {
  background: var(--accent-soft);
}

/* ---------- Alerts ---------- */

.alert-band {
  display: flex;
  gap: 22px;
  align-items: flex-start;
  flex-wrap: wrap;
  padding: 15px 36px;
  background: #fff7f2;
  border-bottom: 1px solid #f0cfc2;
}

.alert-title {
  font-family: var(--mono);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--accent-dark);
  padding-top: 3px;
  white-space: nowrap;
}

.alert-items {
  display: flex;
  gap: 28px;
  flex-wrap: wrap;
  flex: 1;
}

.alert-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-size: 15.5px;
  line-height: 1.5;
}

.alert-dot {
  width: 7px;
  height: 7px;
  margin-top: 8px;
  flex: 0 0 auto;
  background: #d4a017;
}

.alert-item.high .alert-dot {
  background: var(--accent);
}

.alert-item.high .alert-text {
  color: #a62d12;
  font-weight: 600;
}

.alert-item.medium .alert-text {
  color: #7a5a00;
}

.alert-time {
  font-family: var(--mono);
  font-size: 13px;
  color: var(--muted);
  padding-top: 2px;
}

/* ---------- Layout ---------- */

.prompter-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(320px, 0.85fr);
  gap: 24px;
  padding: 26px 36px 0;
  align-items: start;
}

.script-column {
  display: grid;
  gap: 22px;
}

.script-card {
  background: var(--accent-soft);
  border: 1px solid #f0d3c6;
  border-left: 6px solid var(--accent);
  border-radius: 16px;
  padding: 30px 34px 28px;
}

.script-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.script-time {
  font-family: var(--mono);
  font-size: 13px;
  color: var(--accent-dark);
  white-space: nowrap;
}

.script-card h2 {
  margin: 18px 0 14px;
  font-size: 30px;
  line-height: 1.2;
  letter-spacing: -0.03em;
  font-weight: 700;
  color: var(--accent-dark);
}

.script-text {
  margin: 0;
  font-size: 34px;
  line-height: 1.62;
  letter-spacing: -0.01em;
  font-weight: 500;
  color: #241d19;
}

.script-goal {
  display: flex;
  gap: 10px;
  margin-top: 22px;
  font-size: 15px;
  color: #6b5347;
}

.script-goal span {
  font-family: var(--mono);
  font-size: 11.5px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--accent-dark);
  padding-top: 2px;
}

.progress {
  height: 6px;
  margin-top: 18px;
  border-radius: 999px;
  background: rgba(228, 87, 46, 0.18);
  overflow: hidden;
}

.progress span {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--accent);
}

/* ---------- Next segment ---------- */

.next-card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 22px 26px;
}

.next-card h3 {
  margin: 12px 0 8px;
  font-size: 21px;
  letter-spacing: -0.02em;
  font-weight: 700;
}

.next-text {
  margin: 0;
  font-size: 16px;
  line-height: 1.7;
  color: var(--muted);
}

/* ---------- Product ---------- */

.product-column {
  display: grid;
  gap: 22px;
}

.product-card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 26px 28px;
}

.product-card h2 {
  margin: 12px 0 14px;
  font-size: 24px;
  line-height: 1.3;
  letter-spacing: -0.02em;
  font-weight: 700;
}

.price {
  font-family: var(--mono);
  font-size: 38px;
  line-height: 1;
  letter-spacing: -0.04em;
  font-weight: 700;
  color: var(--accent);
}

.product-meta {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  margin: 14px 0 6px;
  font-size: 14.5px;
  color: var(--muted);
}

.points {
  list-style: none;
  margin: 0;
  padding: 0;
}

.points li {
  display: flex;
  gap: 12px;
  padding: 13px 0;
  border-top: 1px solid var(--line);
  font-size: 17px;
  line-height: 1.55;
}

.points li span {
  font-family: var(--mono);
  font-size: 12px;
  color: var(--accent);
  padding-top: 4px;
}

/* ---------- Next products ---------- */

.next-products {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 20px 24px;
}

.next-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.next-chip {
  padding: 6px 11px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 13.5px;
  color: var(--muted);
}

/* ---------- Responsive ---------- */

@media (max-width: 1100px) {
  .prompter-page {
    margin: -24px -20px -64px;
  }

  .prompter-bar {
    padding: 16px 22px;
  }

  .alert-band {
    padding: 14px 22px;
  }

  .prompter-grid {
    grid-template-columns: 1fr;
    padding: 22px 22px 0;
  }

  .script-text {
    font-size: 30px;
  }
}

@media (max-width: 700px) {
  .prompter-title h1 {
    font-size: 18px;
    white-space: normal;
  }

  .prompter-clock {
    padding-left: 12px;
  }

  .prompter-actions {
    width: 100%;
  }

  .script-card {
    padding: 22px 20px;
  }

  .script-card h2 {
    font-size: 24px;
  }

  .script-text {
    font-size: 24px;
    line-height: 1.6;
  }

  .product-card {
    padding: 20px;
  }

  .price {
    font-size: 32px;
  }

  .points li {
    font-size: 16px;
  }
}
</style>
