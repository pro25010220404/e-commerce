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
      backgroundColor: '#1b1b1b',
      borderColor: '#333',
      textStyle: { color: '#f2efe8', fontSize: 11 },
    },
    xAxis: {
      type: 'category',
      data: rows.map((r) => r.t),
      axisLine: { lineStyle: { color: '#333333' } },
      axisTick: { show: false },
      axisLabel: { color: '#8a857c', fontSize: 9, fontFamily: 'monospace' },
    },
    yAxis: [
      {
        type: 'value',
        splitLine: { lineStyle: { color: '#242424', type: 'dashed' } },
        axisLabel: { color: '#8a857c', fontSize: 9, fontFamily: 'monospace' },
      },
      {
        type: 'value',
        splitLine: { show: false },
        axisLabel: { color: '#8a857c', fontSize: 9, fontFamily: 'monospace' },
      },
    ],
    series: [
      {
        name: '在线',
        type: 'line',
        data: rows.map((r) => r.online),
        symbol: 'none',
        lineStyle: { color: '#ff3b30', width: 2 },
        areaStyle: { color: 'rgba(255,59,48,.12)' },
      },
      {
        name: '点击',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r) => r.clicks),
        symbol: 'none',
        lineStyle: { color: '#3ddc84', width: 1.5 },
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
  --c-bg: #0b0b0b;
  --c-panel: #141414;
  --c-panel-2: #191919;
  --c-line: #2c2c2c;
  --c-text: #f2efe8;
  --c-muted: #8a857c;
  --c-red: #ff3b30;
  --c-green: #3ddc84;
  --c-amber: #f2b84b;
  margin: -36px -40px -80px;
  padding: 24px 32px 48px;
  min-height: calc(100vh - 62px);
  background: var(--c-bg);
  color: var(--c-text);
}

.console-loading,
.console-empty {
  padding: 80px 0;
  text-align: center;
  font-family: var(--mono);
  font-size: 10px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--c-muted);
}

.live-bar {
  display: flex;
  align-items: center;
  gap: 22px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--c-line);
}

.live-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: var(--c-red);
  color: #fff;
  padding: 7px 10px;
  font-family: var(--mono);
  font-size: 10px;
  letter-spacing: 0.16em;
}

.live-dot {
  width: 7px;
  height: 7px;
  background: #fff;
  animation: pulse 1.2s steps(2, start) infinite;
}

@keyframes pulse {
  50% { opacity: 0.2; }
}

.live-title {
  flex: 1;
  min-width: 0;
}

.live-kicker {
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--c-muted);
}

.live-title h1 {
  margin: 3px 0 0;
  font-size: 24px;
  line-height: 1.15;
  letter-spacing: -0.03em;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.live-time {
  border-left: 1px solid var(--c-line);
  padding-left: 22px;
}

.live-clock {
  margin-top: 3px;
  font-family: var(--mono);
  font-size: 24px;
  letter-spacing: 0.04em;
}

.live-actions {
  display: flex;
  gap: 8px;
}

.console-btn {
  border: 1px solid var(--c-line);
  background: transparent;
  color: var(--c-text);
  padding: 8px 12px;
  font-family: var(--mono);
  font-size: 9px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.console-btn:hover {
  border-color: var(--c-text);
}

.console-btn-red {
  border-color: var(--c-red);
  color: var(--c-red);
}

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  border-bottom: 1px solid var(--c-line);
}

.console-kpi {
  padding: 16px 14px 14px;
  border-right: 1px solid var(--c-line);
}

.console-kpi:last-child {
  border-right: 0;
}

.console-kpi.alert .console-value {
  color: var(--c-amber);
}

.console-label {
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--c-muted);
}

.console-value {
  margin-top: 7px;
  font-family: var(--mono);
  font-size: 27px;
  line-height: 1;
  letter-spacing: -0.03em;
}

.console-unit {
  margin-left: 3px;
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
  border: 1px solid var(--c-line);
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
  font-size: 16px;
  line-height: 1.3;
  letter-spacing: -0.02em;
}

.console-tag {
  display: inline-flex;
  border: 1px solid var(--c-line);
  padding: 2px 7px;
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--c-muted);
  white-space: nowrap;
}

.console-tag-live {
  border-color: var(--c-red);
  color: var(--c-red);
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
  border: 1px solid var(--c-line);
  background:
    linear-gradient(135deg, rgba(255, 59, 48, 0.16), transparent 55%),
    repeating-linear-gradient(0deg, #1b1b1b, #1b1b1b 10px, #171717 10px, #171717 20px);
  overflow: hidden;
}

.product-swatch {
  position: absolute;
  inset: 26px;
  border: 1px solid rgba(242, 239, 232, 0.28);
  background: linear-gradient(145deg, #d8d1c2, #8c8374);
  box-shadow: 18px 18px 0 rgba(0, 0, 0, 0.25);
}

.product-visual-label {
  position: absolute;
  left: 8px;
  bottom: 8px;
  font-family: var(--mono);
  font-size: 7px;
  letter-spacing: 0.16em;
  color: rgba(242, 239, 232, 0.52);
}

.current-price {
  font-family: var(--mono);
  font-size: 36px;
  line-height: 1;
  letter-spacing: -0.04em;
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
  padding: 3px 7px;
  font-size: 10px;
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
  padding: 3px 7px;
  font-size: 10px;
  color: var(--c-text);
}

.legend {
  display: flex;
  gap: 14px;
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.1em;
  color: var(--c-muted);
}

.legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.legend i {
  width: 7px;
  height: 7px;
  display: inline-block;
}

.legend-red { background: var(--c-red); }
.legend-green { background: var(--c-green); }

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
  border-bottom: 1px solid var(--c-line);
  font-family: var(--mono);
  font-size: 7px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--c-muted);
  font-weight: 400;
}

.console-table td {
  padding: 9px 6px;
  border-bottom: 1px solid #222;
}

.console-table tr.active td {
  background: rgba(255, 59, 48, 0.08);
}

.console-table .mono {
  font-family: var(--mono);
}

.alert-panel {
  border-color: rgba(255, 59, 48, 0.45);
}

.alert-row {
  display: grid;
  grid-template-columns: 48px 1fr;
  gap: 8px;
  padding: 9px 0;
  border-bottom: 1px solid #222;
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
  border-bottom: 1px solid #222;
}

.cue-row:last-child {
  border-bottom: 0;
}

.cue-label {
  display: block;
  margin-bottom: 3px;
  font-family: var(--mono);
  font-size: 8px;
  letter-spacing: 0.12em;
  color: var(--c-red);
  text-transform: uppercase;
}

.cue-text {
  font-size: 11px;
  line-height: 1.65;
  color: var(--c-text);
}

.chat-row {
  display: grid;
  grid-template-columns: 62px 1fr;
  gap: 8px;
  padding: 7px 0;
  border-bottom: 1px solid #222;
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
  border-bottom: 1px solid #222;
  font-size: 11px;
}

.clip-row:last-child {
  border-bottom: 0;
}

.clip-score {
  color: var(--c-red);
  font-size: 12px;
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
    margin: -24px -20px -60px;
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
    font-size: 23px;
  }
}
</style>
