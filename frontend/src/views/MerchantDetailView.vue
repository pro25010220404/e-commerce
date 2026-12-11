<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, formatMoney, formatNumber, statusLabel } from '../api'
import type { Content, Diagnosis, Insight, Merchant, Product, WeeklyMetric } from '../types'
import PageHeader from '../components/PageHeader.vue'
import EChart from '../components/EChart.vue'

interface MerchantDetail extends Merchant {
  products: Product[]
  insights: Insight[]
  contents: Content[]
  weekly: WeeklyMetric[]
}

const route = useRoute()
const router = useRouter()
const merchant = ref<MerchantDetail | null>(null)
const loading = ref(true)
const error = ref('')
const diagnosis = ref<Diagnosis | null>(null)
const diagnosing = ref(false)

async function load() {
  loading.value = true
  error.value = ''
  diagnosis.value = null
  try {
    merchant.value = await api.get<MerchantDetail>(`/merchants/${route.params.id}`)
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => route.params.id, load)

const scoreRows = computed(() => {
  if (!merchant.value) return []
  const labels: Record<string, string> = {
    content: '内容力',
    product: '商品力',
    conversion: '转化力',
    fulfillment: '履约力',
    compliance: '合规力',
  }
  return Object.entries(merchant.value.scores).map(([key, value]) => ({
    key,
    label: labels[key] || key,
    value,
  }))
})

const kindLabels: Record<string, string> = {
  persona: '人群',
  pain: '痛点',
  selling_point: '卖点',
  angle: '内容角度',
}

const weeklyOption = computed(() => {
  const rows = merchant.value?.weekly || []
  return {
    backgroundColor: 'transparent',
    grid: { left: 38, right: 16, top: 18, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#0f1115',
      borderColor: '#0f1115',
      textStyle: { color: '#ffffff', fontSize: 11 },
    },
    xAxis: {
      type: 'category',
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: '#e6e6e1' } },
      axisTick: { show: false },
      axisLabel: { color: '#9a9ea6', fontSize: 9, fontFamily: 'monospace' },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#efefe9', type: 'dashed' } },
      axisLabel: {
        color: '#9a9ea6',
        fontSize: 9,
        fontFamily: 'monospace',
        formatter: (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(1)}w` : `${v}`),
      },
    },
    series: [
      {
        name: 'GMV',
        type: 'bar',
        data: rows.map((r) => Math.round(r.gmv)),
        itemStyle: { color: '#1f4bff' },
        barWidth: '46%',
      },
    ],
  }
})

async function runDiagnosis() {
  if (!merchant.value) return
  diagnosing.value = true
  try {
    diagnosis.value = await api.post<Diagnosis>(`/merchants/${merchant.value.id}/diagnose`)
  } catch (e: any) {
    error.value = e.message || '诊断失败'
  } finally {
    diagnosing.value = false
  }
}

function toWorkbench() {
  router.push({ path: '/workbench', query: { merchant: String(merchant.value?.id || '') } })
}
</script>

<template>
  <div>
    <PageHeader
      index="02.1"
      eyebrow="Merchant Profile / 商家详情"
      :title="merchant?.name || '商家详情'"
      :description="merchant ? `${merchant.category} · ${merchant.city} · 联系人 ${merchant.contact}` : '加载商家档案与诊断结果'"
    >
      <template #actions>
        <button class="btn btn-sm" @click="router.push('/merchants')">← 返回</button>
        <button class="btn btn-sm" :disabled="diagnosing" @click="runDiagnosis">
          {{ diagnosing ? '诊断中…' : '运行 AI 诊断' }}
        </button>
        <button class="btn btn-sm btn-red" @click="toWorkbench">生成内容 →</button>
      </template>
    </PageHeader>

    <div v-if="loading" class="loading">Loading merchant</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else-if="merchant">
      <div class="grid">
        <div class="col-4">
          <div class="card dark">
            <div class="card-kicker">Overall Score</div>
            <div class="score-ring" :style="{ '--v': merchant.score }">
              <div class="score-ring-label">
                <strong>{{ merchant.score }}</strong>
                <small>五维加权 / 100</small>
              </div>
            </div>
            <div class="divider" style="background:rgba(255,255,255,.2)" />
            <div class="spread small" style="color:rgba(252,251,247,.72)">
              <span>月 GMV</span><span class="mono">{{ formatMoney(merchant.gmv_month) }}</span>
            </div>
            <div class="spread small" style="color:rgba(252,251,247,.72);margin-top:8px">
              <span>粉丝</span><span class="mono">{{ formatNumber(merchant.followers) }}</span>
            </div>
            <div class="spread small" style="color:rgba(252,251,247,.72);margin-top:8px">
              <span>状态</span><span class="mono">{{ statusLabel(merchant.status) }}</span>
            </div>
          </div>
        </div>

        <div class="col-8">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Diagnosis / 五维</div>
                <h3 class="card-title">内容、商品、转化、履约、合规</h3>
              </div>
              <span class="tag tag-soft">AI 辅助 · 人工复核</span>
            </div>
            <div v-for="row in scoreRows" :key="row.key" style="margin-bottom:13px">
              <div class="spread" style="margin-bottom:5px">
                <span class="small">{{ row.label }}</span>
                <span class="mono small">{{ row.value }}</span>
              </div>
              <div class="bar"><span :style="{ width: `${row.value}%`, background: row.value < 70 ? '#dc2626' : '#1f4bff' }" /></div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="diagnosis" class="card" style="margin-top:18px">
        <div class="card-head">
          <div>
            <div class="card-kicker">AI Diagnosis / {{ diagnosis.model }}</div>
            <h3 class="card-title">诊断建议 · 综合 {{ diagnosis.overall }} 分</h3>
          </div>
          <span class="tag tag-soft">需人工确认</span>
        </div>
        <div class="grid">
          <div v-for="(item, i) in diagnosis.recommendations" :key="i" class="col-4">
            <div class="tag tag-red" style="margin-bottom:8px">{{ item.priority }}</div>
            <div class="small muted" style="line-height:1.7">{{ item.text }}</div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">03</span><h2>近 7 天成交</h2></div>
        <div class="meta">MERCHANT LEVEL · MOCK</div>
      </div>

      <div class="grid">
        <div class="col-12">
          <div class="card">
            <EChart :option="weeklyOption" height="230px" />
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">04</span><h2>商品与卖点</h2></div>
        <div class="meta">{{ merchant.products.length }} SKUS</div>
      </div>

      <div class="card">
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>商品</th>
                <th>SKU</th>
                <th>售价</th>
                <th>佣金</th>
                <th>库存</th>
                <th>卖点</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in merchant.products" :key="p.id">
                <td style="font-weight:700">{{ p.name }}</td>
                <td class="num">{{ p.sku }}</td>
                <td class="num">¥{{ p.price }}</td>
                <td class="num">{{ Math.round(p.commission_rate * 100) }}%</td>
                <td class="num">{{ p.stock }}</td>
                <td>
                  <span v-for="point in p.selling_points" :key="point" class="tag tag-soft" style="margin:2px 4px 2px 0">{{ point }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">05</span><h2>评论洞察</h2></div>
        <div class="meta">EVIDENCE-BACKED / 原话引用</div>
      </div>

      <div class="grid">
        <div v-for="item in merchant.insights.slice(0, 6)" :key="item.id" class="col-4">
          <div class="card" style="height:100%">
            <div class="spread" style="margin-bottom:10px">
              <span class="tag tag-red">{{ kindLabels[item.kind] || item.kind }}</span>
              <span class="mono tiny muted">{{ item.source_count }} 条样本</span>
            </div>
            <div style="font-weight:700;font-size:15px;line-height:1.4">{{ item.title }}</div>
            <p class="small muted" style="line-height:1.7;margin:8px 0">{{ item.detail }}</p>
            <div class="evidence">{{ item.evidence }}</div>
            <div class="tiny muted" style="margin-top:10px">置信度 {{ item.confidence }}</div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">06</span><h2>内容资产</h2></div>
        <div class="meta">{{ merchant.contents.length }} ITEMS</div>
      </div>

      <div class="card">
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>#</th>
                <th>内容</th>
                <th>钩子</th>
                <th>置信度</th>
                <th>成本</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(c, i) in merchant.contents" :key="c.id">
                <td class="num">{{ String(i + 1).padStart(2, '0') }}</td>
                <td style="font-weight:700;max-width:260px">{{ c.title }}</td>
                <td class="small muted" style="max-width:300px">{{ c.hook }}</td>
                <td><span class="tag" :class="c.confidence === '高' ? 'tag-red' : 'tag-soft'">{{ c.confidence }}</span></td>
                <td class="num">¥{{ (c.cost_cents / 100).toFixed(2) }}</td>
                <td><span class="tag tag-soft">{{ statusLabel(c.status) }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
