<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, formatMoney } from '../api'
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
const online = ref(0)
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
    online.value = data.value.metrics.online
    if (timer) window.clearInterval(timer)
    timer = window.setInterval(() => {
      elapsed.value += 1
      if (elapsed.value % 3 === 0) {
        online.value = Math.max(0, online.value + Math.floor(Math.random() * 9) - 4)
      }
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

const headline = computed(() => {
  if (!data.value) return []
  return [
    { label: '在线人数', value: online.value.toLocaleString('zh-CN'), unit: '人' },
    { label: '直播 GMV', value: formatMoney(data.value.metrics.gmv), unit: '' },
    { label: '成交订单', value: data.value.metrics.orders.toString(), unit: '单' },
  ]
})
</script>

<template>
  <div class="console-page">
    <div v-if="loading" class="console-loading">CONNECTING TO LIVE ROOM…</div>
    <div v-else-if="error" class="console-empty">{{ error }}</div>

    <template v-else-if="data">
      <header class="live-hero">
        <div class="hero-top">
          <span class="live-badge"><i class="live-dot" />LIVE</span>
          <div class="hero-title">
            <div class="hero-kicker">{{ data.session.merchant_name }} / 直播中控</div>
            <h1>{{ data.session.title }}</h1>
          </div>
          <div class="hero-clock">
            <span>已播</span>
            <strong>{{ formatClock(elapsed) }}</strong>
          </div>
          <div class="hero-actions">
            <button class="hero-btn">切下一件 →</button>
            <button class="hero-btn ghost">结束直播</button>
          </div>
        </div>

        <div class="hero-metrics">
          <div v-for="k in headline" :key="k.label">
            <span>{{ k.label }}</span>
            <strong>{{ k.value }}<em v-if="k.unit">{{ k.unit }}</em></strong>
          </div>
          <p class="hero-hint">先看话术，再看系统提醒。</p>
        </div>
      </header>

      <div v-if="data.alerts.length" class="alert-strip">
        <div class="alert-head">系统提醒 · {{ data.alerts.length }}</div>
        <div class="alert-list">
          <div v-for="alert in data.alerts" :key="alert.text" class="alert-item" :class="alert.level">
            <span class="alert-time">{{ alert.time }}</span>
            <span class="alert-text">{{ alert.text }}</span>
          </div>
        </div>
      </div>

      <div class="console-grid">
        <div class="console-main">
          <section v-if="currentSegment" class="panel now-panel">
            <div class="now-head">
              <span class="panel-kicker">现在该说什么</span>
              <span class="now-time">
                {{ segmentClock(currentSegment.start_s) }}–{{ segmentClock(currentSegment.end_s) }} · 本段剩 {{ remaining }}
              </span>
            </div>
            <h2>{{ currentSegment.label }}</h2>
            <p class="now-script">{{ currentSegment.script }}</p>
            <div class="now-goal"><span>本段目标</span>{{ currentSegment.goal }}</div>
            <div class="seg-bar"><span :style="{ width: `${segmentProgress}%` }" /></div>
          </section>

          <section v-if="data.current_product" class="panel product-panel">
            <div class="panel-head">
              <div>
                <span class="panel-kicker">当前商品 · 卖点</span>
                <h2>{{ data.current_product.name }}</h2>
              </div>
              <div class="product-price">¥{{ data.current_product.price }}</div>
            </div>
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
            <div class="next-row">
              <span class="panel-kicker">下一件</span>
              <span v-for="p in data.next_products" :key="p.id" class="next-chip">{{ p.name }}</span>
            </div>
          </section>
        </div>

        <aside class="console-side">
          <section class="panel timeline-panel">
            <div class="panel-head">
              <div>
                <span class="panel-kicker">话术时间轴</span>
                <h2>按时间走</h2>
              </div>
              <span class="timeline-count">{{ timeline.length }} 段</span>
            </div>
            <ol class="timeline">
              <li
                v-for="(seg, i) in timeline"
                :key="seg.start_s"
                :class="{ current: i === currentIndex, past: i < currentIndex }"
              >
                <div class="tl-time">{{ segmentClock(seg.start_s) }}<br />{{ segmentClock(seg.end_s) }}</div>
                <div class="tl-body">
                  <strong>{{ seg.label }}</strong>
                  <p>{{ seg.script }}</p>
                </div>
              </li>
            </ol>
          </section>
        </aside>
      </div>
    </template>
  </div>
</template>

<style scoped>
.console-page {
  --accent: #e4572e;
  --accent-dark: #b83f1c;
  --accent-soft: #fff1eb;
  --ink: #141414;
  --muted: #6b6b6b;
  --line: #e5e1d8;
  --canvas: #f6f4ef;
  --surface: #ffffff;
  margin: -32px -36px -72px;
  padding: 0 0 64px;
  min-height: calc(100vh - 58px);
  background: var(--canvas);
  color: var(--ink);
}

.console-loading,
.console-empty {
  padding: 80px 0;
  text-align: center;
  font-family: var(--mono);
  font-size: 12px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
}

/* ---------- Hero ---------- */

.live-hero {
  background: var(--accent);
  color: #fff;
  padding: 26px 36px 0;
  border-bottom: 3px solid var(--accent-dark);
}

.hero-top {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
}

.live-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: #141414;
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
  background: var(--accent);
  animation: pulse 1.2s steps(2, start) infinite;
}

@keyframes pulse {
  50% { opacity: 0.2; }
}

.hero-title {
  flex: 1;
  min-width: 0;
}

.hero-kicker {
  font-family: var(--mono);
  font-size: 12px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: rgba(255, 255, 255, 0.72);
}

.hero-title h1 {
  margin: 4px 0 0;
  font-size: 30px;
  line-height: 1.15;
  letter-spacing: -0.03em;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.hero-clock {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding-left: 20px;
  border-left: 1px solid rgba(255, 255, 255, 0.35);
}

.hero-clock span {
  font-family: var(--mono);
  font-size: 11px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: rgba(255, 255, 255, 0.7);
}

.hero-clock strong {
  font-family: var(--mono);
  font-size: 24px;
  letter-spacing: 0.02em;
  font-weight: 600;
}

.hero-actions {
  display: flex;
  gap: 8px;
}

.hero-btn {
  border: 1px solid rgba(255, 255, 255, 0.55);
  background: transparent;
  color: #fff;
  padding: 9px 14px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  transition: background 120ms ease;
}

.hero-btn:hover {
  background: rgba(255, 255, 255, 0.14);
}

.hero-btn.ghost {
  border-color: rgba(255, 255, 255, 0.28);
  color: rgba(255, 255, 255, 0.78);
}

.hero-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) minmax(190px, 0.9fr);
  gap: 0;
  margin-top: 22px;
  padding: 20px 0 22px;
  border-top: 1px solid rgba(255, 255, 255, 0.28);
}

.hero-metrics > div {
  padding-right: 24px;
  margin-right: 24px;
  border-right: 1px solid rgba(255, 255, 255, 0.25);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.hero-metrics > div:nth-child(3) {
  border-right: 0;
}

.hero-metrics span {
  font-family: var(--mono);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: rgba(255, 255, 255, 0.72);
}

.hero-metrics strong {
  font-size: 38px;
  line-height: 1;
  letter-spacing: -0.04em;
  font-weight: 700;
}

.hero-metrics em {
  font-style: normal;
  font-size: 14px;
  font-weight: 500;
  color: rgba(255, 255, 255, 0.7);
  margin-left: 5px;
}

.hero-hint {
  display: flex;
  align-items: flex-end;
  margin: 0;
  padding-bottom: 4px;
  font-size: 14px;
  line-height: 1.5;
  color: rgba(255, 255, 255, 0.78);
}

/* ---------- Alert strip ---------- */

.alert-strip {
  display: flex;
  gap: 22px;
  align-items: flex-start;
  flex-wrap: wrap;
  padding: 16px 36px;
  background: #fff7f3;
  border-bottom: 1px solid #f0cfc2;
}

.alert-head {
  font-family: var(--mono);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--accent-dark);
  padding-top: 2px;
  white-space: nowrap;
}

.alert-list {
  display: flex;
  gap: 28px;
  flex-wrap: wrap;
  flex: 1;
}

.alert-item {
  display: flex;
  gap: 10px;
  font-size: 15.5px;
  line-height: 1.5;
}

.alert-item::before {
  content: "";
  width: 7px;
  height: 7px;
  margin-top: 8px;
  flex: 0 0 auto;
  background: #d4a017;
}

.alert-item.high::before {
  background: var(--accent);
}

.alert-time {
  font-family: var(--mono);
  font-size: 13px;
  color: var(--muted);
  padding-top: 3px;
}

.alert-item.high .alert-text {
  color: #a62d12;
  font-weight: 600;
}

.alert-item.medium .alert-text {
  color: #7a5a00;
}

/* ---------- Layout ---------- */

.console-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
  gap: 24px;
  padding: 24px 36px 0;
}

.console-main,
.console-side {
  display: grid;
  gap: 24px;
  align-content: start;
}

.panel {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 26px 28px;
}

.panel-kicker {
  display: inline-block;
  font-family: var(--mono);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
}

.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 18px;
}

.panel h2 {
  margin: 9px 0 0;
  font-size: 24px;
  line-height: 1.25;
  letter-spacing: -0.02em;
  font-weight: 700;
}

/* ---------- Now panel ---------- */

.now-panel {
  background: var(--accent-soft);
  border-color: #f2cbbc;
}

.now-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.now-panel .panel-kicker {
  color: var(--accent-dark);
}

.now-time {
  font-family: var(--mono);
  font-size: 13px;
  color: var(--accent-dark);
  white-space: nowrap;
}

.now-panel h2 {
  margin: 16px 0 12px;
  font-size: 32px;
  color: var(--accent-dark);
}

.now-script {
  margin: 0;
  font-size: 21px;
  line-height: 1.75;
  letter-spacing: -0.01em;
  color: #2b211d;
}

.now-goal {
  display: flex;
  gap: 10px;
  margin-top: 18px;
  font-size: 14px;
  color: var(--muted);
}

.now-goal span {
  font-family: var(--mono);
  font-size: 11px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--accent-dark);
  padding-top: 2px;
}

.seg-bar {
  height: 6px;
  margin-top: 16px;
  border-radius: 999px;
  background: rgba(228, 87, 46, 0.18);
  overflow: hidden;
}

.seg-bar span {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--accent);
}

/* ---------- Product ---------- */

.product-price {
  font-family: var(--mono);
  font-size: 36px;
  line-height: 1;
  letter-spacing: -0.04em;
  font-weight: 700;
  color: var(--accent);
}

.product-meta {
  display: flex;
  gap: 22px;
  flex-wrap: wrap;
  margin: 16px 0 8px;
  font-size: 15px;
  color: var(--muted);
}

.points {
  list-style: none;
  margin: 0;
  padding: 0;
}

.points li {
  display: flex;
  gap: 14px;
  padding: 12px 0;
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

.next-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
}

.next-chip {
  padding: 5px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 13.5px;
  color: var(--muted);
}

/* ---------- Timeline ---------- */

.timeline-count {
  font-family: var(--mono);
  font-size: 12px;
  color: var(--muted);
  padding-top: 4px;
}

.timeline {
  list-style: none;
  margin: 18px 0 0;
  padding: 0;
}

.timeline li {
  display: grid;
  grid-template-columns: 62px 1fr;
  gap: 14px;
  padding: 14px 0;
  border-top: 1px solid var(--line);
  opacity: 0.62;
}

.timeline li.current {
  opacity: 1;
  margin: 0 -12px;
  padding: 14px 12px;
  border-top-color: transparent;
  border-radius: 10px;
  background: var(--accent-soft);
}

.timeline li.past {
  opacity: 0.36;
}

.tl-time {
  font-family: var(--mono);
  font-size: 13px;
  line-height: 1.55;
  color: var(--muted);
}

.timeline li.current .tl-time {
  color: var(--accent-dark);
}

.tl-body strong {
  font-size: 16.5px;
  font-weight: 650;
}

.tl-body p {
  margin: 5px 0 0;
  font-size: 14px;
  line-height: 1.65;
  color: var(--muted);
}

.timeline li.current .tl-body p {
  color: #5a4036;
}

/* ---------- Responsive ---------- */

@media (max-width: 1100px) {
  .console-page {
    margin: -24px -20px -64px;
  }

  .live-hero {
    padding: 20px 22px 0;
  }

  .alert-strip {
    padding: 14px 22px;
  }

  .console-grid {
    grid-template-columns: 1fr;
    padding: 20px 22px 0;
  }

  .hero-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .hero-hint {
    grid-column: 1 / -1;
    padding-top: 10px;
  }
}

@media (max-width: 700px) {
  .hero-title h1 {
    font-size: 22px;
    white-space: normal;
  }

  .hero-clock {
    padding-left: 12px;
  }

  .hero-metrics {
    grid-template-columns: 1fr;
    gap: 14px;
  }

  .hero-metrics > div {
    border-right: 0;
    padding-right: 0;
    margin-right: 0;
  }

  .hero-metrics strong {
    font-size: 30px;
  }

  .alert-list {
    flex-direction: column;
    gap: 10px;
  }

  .panel {
    padding: 20px;
  }

  .now-panel h2 {
    font-size: 26px;
  }

  .now-script {
    font-size: 18px;
  }

  .product-price {
    font-size: 28px;
  }

  .timeline li {
    grid-template-columns: 52px;
  }
}
</style>
