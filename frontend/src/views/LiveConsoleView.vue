<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, formatMoney, statusLabel } from '../api'
import type { Clip, LiveSession, Product } from '../types'
import EChart from '../components/EChart.vue'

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
  products: (Product & { state: string; sold: number })[]
  trend: { t: string; online: number; clicks: number }[]
  chat: { user: string; text: string; type: string }[]
  alerts: { level: string; text: string; time: string }[]
  tips: { label: string; text: string }[]
  clips: Clip[]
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

const trendOption = computed(() => {
  const rows = data.value?.trend || []
  return {
    backgroundColor: 'transparent',
    grid: { left: 42, right: 42, top: 22, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#0c0d10',
      borderColor: '#262931',
      textStyle: { color: '#e8eaed', fontSize: 11 },
    },
    xAxis: {
      type: 'category',
      data: rows.map((r) => r.t),
      axisLine: { lineStyle: { color: '#262931' } },
      axisTick: { show: false },
      axisLabel: { color: '#7b808a', fontSize: 9, fontFamily: 'monospace' },
    },
    yAxis: [
      {
        type: 'value',
        splitLine: { lineStyle: { color: '#1d2027', type: 'dashed' } },
        axisLabel: { color: '#7b808a', fontSize: 9, fontFamily: 'monospace' },
      },
      {
        type: 'value',
        splitLine: { show: false },
        axisLabel: { color: '#7b808a', fontSize: 9, fontFamily: 'monospace' },
      },
    ],
    series: [
      {
        name: '在线',
        type: 'line',
        data: rows.map((r) => r.online),
        symbol: 'none',
        lineStyle: { color: '#34d399', width: 2 },
        areaStyle: { color: 'rgba(52,211,153,.12)' },
      },
      {
        name: '点击',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r) => r.clicks),
        symbol: 'none',
        lineStyle: { color: '#5b7cff', width: 1.5 },
      },
    ],
  }
})

const kpis = computed(() => {
  if (!data.value) return []
  return [
    { label: '在线人数', value: online.value.toLocaleString('zh-CN'), unit: '人' },
    { label: '平均停留', value: `${Math.floor(data.value.metrics.avg_stay_s / 60)}′${String(data.value.metrics.avg_stay_s % 60).padStart(2, '0')}″`, unit: '' },
    { label: '商品点击', value: data.value.metrics.clicks.toString(), unit: '次' },
    { label: '成交订单', value: data.value.metrics.orders.toString(), unit: '单' },
    { label: '直播 GMV', value: formatMoney(data.value.metrics.gmv), unit: '' },
    { label: '违规提醒', value: data.value.metrics.violations.toString(), unit: '条' },
  ]
})
</script>

<template>
  <div class="console-page">
    <div v-if="loading" class="console-loading">CONNECTING TO LIVE ROOM…</div>
    <div v-else-if="error" class="console-empty">{{ error }}</div>

    <template v-else-if="data">
      <header class="live-bar">
        <div class="live-state">
          <span class="live-dot" />
          <span>LIVE</span>
        </div>
        <div class="live-title">
          <div class="live-kicker">{{ data.session.merchant_name }} / 直播中控</div>
          <h1>{{ data.session.title }}</h1>
        </div>
        <div class="live-time">
          <div class="live-kicker">已播时长</div>
          <div class="live-clock">{{ formatClock(elapsed) }}</div>
        </div>
        <div class="live-actions">
          <button class="console-btn">切下一件 →</button>
          <button class="console-btn console-btn-red">结束直播</button>
        </div>
      </header>

      <div class="kpi-strip">
        <div v-for="(k, i) in kpis" :key="k.label" class="console-kpi" :class="{ alert: i === 5 }">
          <div class="console-label">{{ k.label }}</div>
          <div class="console-value">{{ k.value }}<span v-if="k.unit" class="console-unit">{{ k.unit }}</span></div>
        </div>
      </div>

      <div class="console-grid">
        <div class="console-main">
          <section class="console-panel current-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">On Stage / 当前讲解</div>
                <h2>{{ data.current_product?.name || '未排品' }}</h2>
              </div>
              <span class="console-tag">讲解中</span>
            </div>
            <div class="current-body">
              <div class="product-visual">
                <div class="product-swatch" />
                <div class="product-visual-label">60S / COTTON</div>
              </div>
              <div class="current-info">
                <div class="current-price">¥{{ data.current_product?.price }}</div>
                <div class="current-meta">
                  <span>库存 {{ data.current_product?.stock }}</span>
                  <span>佣金 {{ Math.round((data.current_product?.commission_rate || 0) * 100) }}%</span>
                  <span>已售 {{ data.current_product?.sold }}</span>
                </div>
                <div class="current-points">
                  <span v-for="point in data.current_product?.selling_points || []" :key="point">{{ point }}</span>
                </div>
                <div class="next-row">
                  <span class="console-label">NEXT</span>
                  <span v-for="p in data.next_products" :key="p.id" class="next-chip">{{ p.name }}</span>
                </div>
              </div>
            </div>
          </section>

          <section class="console-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">Realtime / 实时趋势</div>
                <h2>在线与点击</h2>
              </div>
              <div class="legend">
                <span><i class="legend-red" />在线</span>
                <span><i class="legend-green" />点击</span>
              </div>
            </div>
            <EChart :option="trendOption" height="230px" />
          </section>

          <section class="console-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">Lineup / 排品</div>
                <h2>讲解顺序</h2>
              </div>
              <span class="console-tag console-tag-muted">{{ data.products.length }} SKUS</span>
            </div>
            <div class="console-table-wrap">
              <table class="console-table">
                <thead>
                  <tr><th>#</th><th>商品</th><th>价格</th><th>库存</th><th>已售</th><th>状态</th></tr>
                </thead>
                <tbody>
                  <tr v-for="(p, i) in data.products" :key="p.id" :class="{ active: p.state === '讲解中' }">
                    <td class="mono">{{ String(i + 1).padStart(2, '0') }}</td>
                    <td>{{ p.name }}</td>
                    <td class="mono">¥{{ p.price }}</td>
                    <td class="mono">{{ p.stock }}</td>
                    <td class="mono">{{ p.sold }}</td>
                    <td><span class="console-tag" :class="{ 'console-tag-live': p.state === '讲解中' }">{{ p.state }}</span></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <aside class="console-side">
          <section class="console-panel alert-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">Alerts / 实时提醒</div>
                <h2>需要立刻处理</h2>
              </div>
              <span class="console-tag console-tag-red">AI</span>
            </div>
            <div v-for="alert in data.alerts" :key="alert.text" class="alert-row" :class="alert.level">
              <span class="alert-time mono">{{ alert.time }}</span>
              <span class="alert-text">{{ alert.text }}</span>
            </div>
          </section>

          <section class="console-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">Cues / 话术提示</div>
                <h2>现在该说什么</h2>
              </div>
            </div>
            <div v-for="tip in data.tips" :key="tip.label" class="cue-row">
              <span class="cue-label">{{ tip.label }}</span>
              <span class="cue-text">{{ tip.text }}</span>
            </div>
          </section>

          <section class="console-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">Chat / 实时互动</div>
                <h2>观众在问什么</h2>
              </div>
              <span class="console-tag console-tag-muted">LIVE</span>
            </div>
            <div v-for="msg in data.chat" :key="msg.user + msg.text" class="chat-row" :class="{ question: msg.type === 'question' }">
              <span class="chat-user">{{ msg.user }}</span>
              <span class="chat-text">{{ msg.text }}</span>
            </div>
          </section>

          <section class="console-panel">
            <div class="console-panel-head">
              <div>
                <div class="console-label">Clips / 切片候选</div>
                <h2>刚生成的高光</h2>
              </div>
              <span class="console-tag console-tag-muted">TOP 3</span>
            </div>
            <div v-for="clip in data.clips" :key="clip.id" class="clip-row">
              <span class="clip-score mono">{{ clip.score }}</span>
              <span class="clip-text">{{ clip.reason }}</span>
              <span class="clip-status">{{ statusLabel(clip.status) }}</span>
            </div>
          </section>
        </aside>
      </div>
    </template>
  </div>
</template>

<style scoped>
.console-page {
  --c-bg: #0c0d10;
  --c-panel: #13151a;
  --c-panel-2: #191b21;
  --c-line: #262931;
  --c-text: #e8eaed;
  --c-muted: #7b808a;
  --c-red: #f87171;
  --c-green: #34d399;
  --c-amber: #fbbf24;
  --c-blue: #5b7cff;
  margin: -32px -36px -72px;
  padding: 22px 28px 52px;
  min-height: calc(100vh - 58px);
  background-color: var(--c-bg);
  background-image:
    linear-gradient(to right, rgba(255, 255, 255, 0.028) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(255, 255, 255, 0.028) 1px, transparent 1px);
  background-size: 72px 72px;
  color: var(--c-text);
}

.console-loading,
.console-empty {
  padding: 80px 0;
  text-align: center;
  font-family: var(--mono);
  font-size: 10px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--c-muted);
}

.live-bar {
  display: flex;
  align-items: center;
  gap: 20px;
  padding-bottom: 16px;
  border-bottom: 2px solid var(--c-line);
}

.live-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: var(--c-green);
  color: #101010;
  border: 2px solid var(--c-text);
  padding: 6px 9px;
  font-family: var(--mono);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.14em;
}

.live-dot {
  width: 7px;
  height: 7px;
  background: #101010;
  animation: pulse 1.2s steps(2, start) infinite;
}

@keyframes pulse {
  50% { opacity: 0.15; }
}

.live-title {
  flex: 1;
  min-width: 0;
}

.live-kicker {
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--c-muted);
}

.live-title h1 {
  margin: 3px 0 0;
  font-family: var(--display);
  font-size: 24px;
  line-height: 1.15;
  letter-spacing: -0.03em;
  font-weight: 900;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.live-time {
  border-left: 1px solid var(--c-line);
  padding-left: 20px;
}

.live-clock {
  margin-top: 3px;
  font-family: var(--mono);
  font-size: 24px;
  letter-spacing: 0.04em;
  color: var(--c-green);
}

.live-actions {
  display: flex;
  gap: 8px;
}

.console-btn {
  border: 1.5px solid var(--c-line);
  background: transparent;
  color: var(--c-text);
  padding: 8px 12px;
  font-family: var(--mono);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  transition: background 100ms ease, color 100ms ease, border-color 100ms ease;
}

.console-btn:hover {
  background: var(--c-text);
  color: #101010;
  border-color: var(--c-text);
}

.console-btn-red {
  border-color: var(--c-red);
  color: var(--c-red);
}

.console-btn-red:hover {
  background: var(--c-red);
  color: #101010;
  border-color: var(--c-red);
}

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  border: 2px solid var(--c-text);
  margin-top: 16px;
}

.console-kpi {
  padding: 14px 13px 12px;
  border-right: 1.5px solid var(--c-line);
}

.console-kpi:last-child {
  border-right: 0;
}

.console-kpi:nth-child(1) { background: #171a20; }
.console-kpi.alert { background: rgba(255, 106, 90, 0.14); }

.console-kpi.alert .console-value {
  color: var(--c-amber);
}

.console-label {
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--c-muted);
}

.console-value {
  margin-top: 7px;
  font-family: var(--display);
  font-size: 27px;
  line-height: 1;
  letter-spacing: -0.04em;
  font-weight: 900;
}

.console-unit {
  margin-left: 3px;
  font-family: var(--mono);
  font-size: 9px;
  color: var(--c-muted);
}

.console-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(320px, 0.9fr);
  gap: 16px;
  margin-top: 16px;
}

.console-main,
.console-side {
  display: grid;
  gap: 16px;
  align-content: start;
}

.console-panel {
  border: 1.5px solid var(--c-line);
  background: var(--c-panel);
  padding: 16px;
}

.console-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px;
  margin-bottom: 14px;
}

.console-panel-head h2 {
  margin: 4px 0 0;
  font-family: var(--display);
  font-size: 17px;
  line-height: 1.25;
  letter-spacing: -0.02em;
  font-weight: 900;
}

.console-tag {
  display: inline-flex;
  border: 1.5px solid var(--c-line);
  padding: 2px 6px;
  font-family: var(--mono);
  font-size: 8px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--c-muted);
  white-space: nowrap;
}

.console-tag-live {
  border-color: var(--c-green);
  color: var(--c-green);
}

.console-tag-red {
  border-color: var(--c-red);
  color: var(--c-red);
}

.console-tag-muted {
  color: var(--c-muted);
}

.current-body {
  display: grid;
  grid-template-columns: 170px minmax(0, 1fr);
  gap: 18px;
}

.product-visual {
  position: relative;
  min-height: 150px;
  border: 2px solid var(--c-text);
  background:
    repeating-linear-gradient(0deg, #1d1d1d, #1d1d1d 9px, #161616 9px, #161616 18px);
  overflow: hidden;
}

.product-swatch {
  position: absolute;
  inset: 24px;
  border: 2px solid #101010;
  background: var(--c-blue);
  box-shadow: 10px 10px 0 rgba(0, 0, 0, 0.5);
}

.product-swatch::after {
  content: "";
  position: absolute;
  inset: 22px;
  border: 2px solid rgba(16, 16, 16, 0.35);
}

.product-visual-label {
  position: absolute;
  left: 8px;
  bottom: 7px;
  font-family: var(--mono);
  font-size: 7px;
  letter-spacing: 0.14em;
  color: rgba(242, 239, 230, 0.6);
}

.current-price {
  font-family: var(--display);
  font-size: 38px;
  line-height: 1;
  letter-spacing: -0.05em;
  font-weight: 900;
}

.current-meta {
  display: flex;
  gap: 16px;
  margin-top: 9px;
  font-size: 11px;
  color: var(--c-muted);
}

.current-points {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}

.current-points span {
  border: 1px solid var(--c-line);
  padding: 3px 6px;
  font-family: var(--mono);
  font-size: 9px;
  color: var(--c-muted);
}

.next-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 14px;
}

.next-chip {
  border: 1px solid var(--c-line);
  padding: 3px 6px;
  font-size: 9.5px;
  color: var(--c-text);
}

.legend {
  display: flex;
  gap: 14px;
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.08em;
  color: var(--c-muted);
}

.legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.legend i {
  width: 8px;
  height: 8px;
  display: inline-block;
}

.legend-red { background: var(--c-green); }
.legend-green { background: #5c7cff; }

.console-table-wrap {
  overflow-x: auto;
}

.console-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 11px;
}

.console-table th {
  text-align: left;
  padding: 7px 6px;
  background: #181b21;
  border-bottom: 1.5px solid var(--c-line);
  font-family: var(--mono);
  font-size: 7px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: #e8eaed;
  font-weight: 700;
}

.console-table td {
  padding: 9px 6px;
  border-bottom: 1px solid #2a2a2a;
}

.console-table tbody tr:last-child td {
  border-bottom: 0;
}

.console-table tr.active td {
  background: rgba(91, 124, 255, 0.08);
}

.console-table tr.active td:first-child {
  box-shadow: inset 3px 0 0 var(--c-green);
}

.console-table .mono {
  font-family: var(--mono);
}

.alert-panel {
  border-color: var(--c-red);
}

.alert-row {
  display: grid;
  grid-template-columns: 48px 1fr;
  gap: 8px;
  padding: 9px 0;
  border-bottom: 1px solid #2a2a2a;
}

.alert-row:last-child {
  border-bottom: 0;
}

.alert-time {
  font-size: 8px;
  color: var(--c-muted);
}

.alert-text {
  font-size: 11px;
  line-height: 1.6;
}

.alert-row.high .alert-text {
  color: var(--c-red);
}

.alert-row.medium .alert-text {
  color: var(--c-amber);
}

.cue-row {
  padding: 9px 0;
  border-bottom: 1px solid #2a2a2a;
}

.cue-row:last-child {
  border-bottom: 0;
}

.cue-label {
  display: block;
  margin-bottom: 3px;
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.1em;
  color: var(--c-blue);
  text-transform: uppercase;
}

.cue-text {
  font-size: 11px;
  line-height: 1.6;
  color: var(--c-text);
}

.chat-row {
  display: grid;
  grid-template-columns: 62px 1fr;
  gap: 8px;
  padding: 7px 0;
  border-bottom: 1px solid #2a2a2a;
  font-size: 11px;
}

.chat-row:last-child {
  border-bottom: 0;
}

.chat-user {
  color: var(--c-muted);
  font-family: var(--mono);
  font-size: 9px;
}

.chat-row.question .chat-text {
  color: var(--c-amber);
}

.clip-row {
  display: grid;
  grid-template-columns: 30px 1fr auto;
  gap: 8px;
  align-items: start;
  padding: 8px 0;
  border-bottom: 1px solid #2a2a2a;
  font-size: 11px;
}

.clip-row:last-child {
  border-bottom: 0;
}

.clip-score {
  color: var(--c-green);
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 700;
}

.clip-text {
  line-height: 1.5;
}

.clip-status {
  font-family: var(--mono);
  font-size: 8px;
  color: var(--c-muted);
}

@media (max-width: 1100px) {
  .console-page {
    margin: -24px -20px -64px;
    padding: 20px;
  }

  .kpi-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .console-kpi:nth-child(3) {
    border-right: 0;
  }

  .console-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 700px) {
  .live-bar {
    flex-wrap: wrap;
    gap: 12px;
  }

  .live-title {
    flex: 1 1 100%;
    order: 3;
  }

  .live-time {
    border-left: 0;
    padding-left: 0;
  }

  .kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .current-body {
    grid-template-columns: 1fr;
  }

  .product-visual {
    min-height: 110px;
  }

  .console-value {
    font-size: 22px;
  }
}
</style>
