<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, formatMoney, formatNumber, statusLabel } from '../api'
import type { DashboardData } from '../types'
import PageHeader from '../components/PageHeader.vue'
import StatCard from '../components/StatCard.vue'
import EChart from '../components/EChart.vue'

const data = ref<DashboardData | null>(null)
const loading = ref(true)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await api.get<DashboardData>('/dashboard')
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)

const weeklyOption = computed(() => {
  const rows = data.value?.weekly || []
  return {
    backgroundColor: 'transparent',
    grid: { left: 46, right: 42, top: 34, bottom: 28 },
    legend: {
      top: 0,
      right: 0,
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: '#746f65', fontSize: 9, fontFamily: 'monospace' },
      data: ['GMV', '播放'],
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#111111',
      borderColor: '#111111',
      textStyle: { color: '#fcfbf7', fontSize: 11 },
      axisPointer: { type: 'line', lineStyle: { color: '#d71920', width: 1 } },
    },
    xAxis: {
      type: 'category',
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: '#111111' } },
      axisTick: { show: false },
      axisLabel: { color: '#746f65', fontSize: 9, fontFamily: 'monospace' },
    },
    yAxis: [
      {
        type: 'value',
        name: 'GMV',
        nameTextStyle: { color: '#746f65', fontSize: 9, fontFamily: 'monospace' },
        splitLine: { lineStyle: { color: '#d5d0c4', type: 'dashed' } },
        axisLabel: {
          color: '#746f65',
          fontSize: 9,
          fontFamily: 'monospace',
          formatter: (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(1)}w` : `${v}`),
        },
      },
      {
        type: 'value',
        name: '播放',
        nameTextStyle: { color: '#746f65', fontSize: 9, fontFamily: 'monospace' },
        splitLine: { show: false },
        axisLabel: {
          color: '#746f65',
          fontSize: 9,
          fontFamily: 'monospace',
          formatter: (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(0)}w` : `${v}`),
        },
      },
    ],
    series: [
      {
        name: 'GMV',
        type: 'bar',
        data: rows.map((r) => Math.round(r.gmv)),
        itemStyle: { color: '#d71920' },
        barWidth: '44%',
      },
      {
        name: '播放',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r) => r.plays),
        symbol: 'rect',
        symbolSize: 5,
        lineStyle: { color: '#111111', width: 1.5 },
        itemStyle: { color: '#111111' },
      },
    ],
  }
})

const pipelineMax = computed(() => Math.max(1, ...(data.value?.pipeline || []).map((p) => p.count)))

function dateLabel(value: string) {
  return value ? value.slice(5, 10).replace('-', '.') : '—'
}
</script>

<template>
  <div>
    <PageHeader
      index="01"
      eyebrow="Overview / 经营总览"
      title="把内容变成可复盘的生意"
      description="商家、内容、直播切片与成交数据在同一张桌上。AI 负责初稿和批量处理，人负责选版、终审和发布。"
    >
      <template #actions>
        <button class="btn btn-sm" @click="load">刷新数据</button>
        <router-link class="btn btn-sm btn-dark" to="/workbench">进入工作台 →</router-link>
      </template>
    </PageHeader>

    <div v-if="loading" class="loading">Loading dashboard</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else-if="data">
      <div class="grid">
        <div v-for="(kpi, i) in data.kpis" :key="kpi.label" class="col-2">
          <StatCard
            :label="kpi.label"
            :value="kpi.value"
            :unit="kpi.unit"
            :note="kpi.note"
            :tone="i === 0 ? 'dark' : i === 3 ? 'red' : 'light'"
          />
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">02</span><h2>最近 7 天</h2></div>
        <div class="meta">GMV / PLAY VOLUME · MOCK DATA</div>
      </div>

      <div class="grid">
        <div class="col-8">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Performance</div>
                <h3 class="card-title">成交与播放走势</h3>
              </div>
              <div class="tag tag-soft">近 7 天</div>
            </div>
            <EChart :option="weeklyOption" height="288px" />
          </div>
        </div>

        <div class="col-4">
          <div class="card dark">
            <div class="card-head">
              <div>
                <div class="card-kicker">Content Pipeline</div>
                <h3 class="card-title">内容流水线</h3>
              </div>
              <div class="tag" style="border-color:#fcfbf7;color:#fcfbf7">LIVE</div>
            </div>
            <div v-for="item in data.pipeline" :key="item.status" style="margin-bottom:14px">
              <div class="spread" style="margin-bottom:5px">
                <span class="small">{{ item.label }}</span>
                <span class="mono small">{{ item.count }}</span>
              </div>
              <div class="bar" style="border-color:rgba(252,251,247,.35);background:rgba(252,251,247,.12)">
                <span :style="{ width: `${(item.count / pipelineMax) * 100}%`, background: item.status === 'published' ? '#d71920' : '#fcfbf7' }" />
              </div>
            </div>
            <div class="divider" style="background:rgba(252,251,247,.22)" />
            <div class="spread small" style="color:rgba(252,251,247,.62)">
              <span>洞察条目</span>
              <span class="mono">{{ data.meta.insight_count }}</span>
            </div>
            <div class="spread small" style="color:rgba(252,251,247,.62);margin-top:8px">
              <span>当前模型</span>
              <span class="mono">{{ data.meta.model }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">03</span><h2>内容表现</h2></div>
        <div class="meta">TOP 5 BY PLAY VOLUME</div>
      </div>

      <div class="grid">
        <div class="col-7">
          <div class="card">
            <div class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>内容</th>
                    <th>商家</th>
                    <th>播放</th>
                    <th>GMV</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(row, i) in data.top_contents" :key="row.id">
                    <td class="num">{{ String(i + 1).padStart(2, '0') }}</td>
                    <td>
                      <div style="font-weight:700;max-width:280px">{{ row.title }}</div>
                      <div class="small muted" style="margin-top:3px">{{ row.hook }}</div>
                    </td>
                    <td>{{ row.merchant_name }}</td>
                    <td class="num">{{ formatNumber(row.plays || 0) }}</td>
                    <td class="num">{{ formatMoney(row.gmv || 0) }}</td>
                    <td><span class="tag tag-red">{{ statusLabel(row.status) }}</span></td>
                  </tr>
                  <tr v-if="!data.top_contents.length">
                    <td colspan="6" class="muted">暂无已发布内容</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div class="col-5">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Recent Activity</div>
                <h3 class="card-title">最近动作</h3>
              </div>
              <span class="tag tag-soft">AI 生成</span>
            </div>
            <div v-for="item in data.activity" :key="item.id" style="padding:10px 0;border-bottom:1px solid var(--line-soft)">
              <div class="spread">
                <span class="tag" :class="item.confidence === '高' ? 'tag-red' : 'tag-soft'">{{ item.confidence }}置信</span>
                <span class="mono tiny muted">{{ dateLabel(item.created_at) }}</span>
              </div>
              <div class="small" style="margin-top:6px;font-weight:700">{{ item.title }}</div>
              <div class="tiny muted" style="margin-top:2px">{{ item.merchant }} · {{ statusLabel(item.status) }}</div>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
