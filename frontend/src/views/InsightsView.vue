<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api'
import type { Insight, Merchant, Product } from '../types'
import PageHeader from '../components/PageHeader.vue'

const merchants = ref<Merchant[]>([])
const products = ref<Product[]>([])
const insights = ref<Insight[]>([])
const merchantId = ref<number | null>(null)
const productId = ref<number | null>(null)
const loading = ref(true)
const analyzing = ref(false)
const error = ref('')
const tab = ref<'all' | Insight['kind']>('all')
const toast = ref('')

const kindLabels: Record<string, string> = {
  persona: '人群',
  pain: '痛点',
  selling_point: '卖点',
  angle: '内容角度',
}

const tabs: { key: 'all' | Insight['kind']; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'persona', label: '人群' },
  { key: 'pain', label: '痛点' },
  { key: 'selling_point', label: '卖点' },
  { key: 'angle', label: '内容角度' },
]

const filtered = computed(() => (tab.value === 'all' ? insights.value : insights.value.filter((i) => i.kind === tab.value)))
const counts = computed(() => ({
  persona: insights.value.filter((i) => i.kind === 'persona').length,
  pain: insights.value.filter((i) => i.kind === 'pain').length,
  selling_point: insights.value.filter((i) => i.kind === 'selling_point').length,
  angle: insights.value.filter((i) => i.kind === 'angle').length,
}))

async function loadMerchants() {
  loading.value = true
  error.value = ''
  try {
    merchants.value = await api.get<Merchant[]>('/merchants')
    if (merchants.value.length) {
      merchantId.value = merchants.value[0].id
      await loadMerchant(merchantId.value)
    }
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadMerchant(id: number) {
  const detail = await api.get<Merchant & { products: Product[]; insights: Insight[] }>(`/merchants/${id}`)
  products.value = detail.products || []
  insights.value = detail.insights || []
  productId.value = products.value[0]?.id ?? null
}

async function loadInsights() {
  if (!merchantId.value) return
  insights.value = await api.get<Insight[]>(`/merchants/${merchantId.value}/insights`)
}

async function runAnalyze() {
  if (!merchantId.value) return
  analyzing.value = true
  try {
    const result = await api.post<{ count: number; items: Insight[] }>('/insights/analyze', {
      merchant_id: merchantId.value,
      product_id: productId.value,
    })
    insights.value = result.items
    tab.value = 'all'
    toast.value = `AI 已生成 ${result.count} 条洞察，均附原话证据`
    setTimeout(() => (toast.value = ''), 3200)
  } catch (e: any) {
    toast.value = e.message || '分析失败'
    setTimeout(() => (toast.value = ''), 3200)
  } finally {
    analyzing.value = false
  }
}

onMounted(loadMerchants)
watch(merchantId, async (id) => {
  if (!id) return
  try {
    await loadMerchant(id)
  } catch (e: any) {
    error.value = e.message || '加载失败'
  }
})

const totalSamples = computed(() => insights.value.reduce((sum, i) => sum + i.source_count, 0))
</script>

<template>
  <div>
    <PageHeader
      index="03"
      eyebrow="Review Intelligence / 评论洞察"
      title="从评论里找卖点"
      description="不是让模型凭空写卖点，而是先把评论聚类，再由模型归纳。每条结论都带原话证据，可点开核对。"
    >
      <template #actions>
        <button class="btn btn-sm" @click="loadInsights">刷新</button>
        <button class="btn btn-sm btn-red" :disabled="analyzing || !merchantId" @click="runAnalyze">
          {{ analyzing ? '分析中…' : '运行 AI 洞察 →' }}
        </button>
      </template>
    </PageHeader>

    <div class="card" style="margin-bottom:20px">
      <div class="grid">
        <div class="col-4">
          <div class="field">
            <label>商家</label>
            <select v-model.number="merchantId" class="select">
              <option v-for="m in merchants" :key="m.id" :value="m.id">{{ m.name }} · {{ m.category }}</option>
            </select>
          </div>
        </div>
        <div class="col-4">
          <div class="field">
            <label>商品</label>
            <select v-model.number="productId" class="select">
              <option v-for="p in products" :key="p.id" :value="p.id">{{ p.name }}</option>
            </select>
          </div>
        </div>
        <div class="col-4">
          <div class="field">
            <label>数据口径</label>
            <div class="input mono small" style="display:flex;align-items:center">
              {{ insights.length }} 条洞察 / {{ totalSamples }} 条样本
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="loading" class="loading">Loading insights</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else>
      <div class="grid" style="margin-bottom:22px">
        <div class="col-3">
          <div class="card red">
            <div class="stat-label" style="color:rgba(255,255,255,.7)">Personas</div>
            <div class="stat-value">{{ counts.persona }}<span class="stat-unit" style="color:rgba(255,255,255,.7)">类</span></div>
            <div class="stat-note" style="color:rgba(255,255,255,.75);border-color:rgba(255,255,255,.35)">人群画像</div>
          </div>
        </div>
        <div class="col-3">
          <div class="card dark">
            <div class="stat-label" style="color:rgba(255,255,255,.6)">Pains</div>
            <div class="stat-value">{{ counts.pain }}<span class="stat-unit" style="color:rgba(255,255,255,.6)">类</span></div>
            <div class="stat-note" style="color:rgba(255,255,255,.6);border-color:rgba(255,255,255,.22)">高频异议</div>
          </div>
        </div>
        <div class="col-3">
          <div class="card">
            <div class="stat-label">Selling Points</div>
            <div class="stat-value">{{ counts.selling_point }}<span class="stat-unit">个</span></div>
            <div class="stat-note">可拍卖点</div>
          </div>
        </div>
        <div class="col-3">
          <div class="card">
            <div class="stat-label">Angles</div>
            <div class="stat-value">{{ counts.angle }}<span class="stat-unit">个</span></div>
            <div class="stat-note">内容角度</div>
          </div>
        </div>
      </div>

      <div class="tabs">
        <button v-for="t in tabs" :key="t.key" class="tab" :class="{ active: tab === t.key }" @click="tab = t.key">
          {{ t.label }} <span class="mono">/ {{ t.key === 'all' ? insights.length : counts[t.key] }}</span>
        </button>
      </div>

      <div class="grid">
        <div v-for="item in filtered" :key="item.id" class="col-4">
          <div class="card" style="height:100%;display:flex;flex-direction:column">
            <div class="spread" style="margin-bottom:10px">
              <span class="tag tag-red">{{ kindLabels[item.kind] || item.kind }}</span>
              <span class="mono tiny muted">{{ item.source_count }} 条样本</span>
            </div>
            <div style="font-weight:700;font-size:16px;line-height:1.35">{{ item.title }}</div>
            <p class="small muted" style="line-height:1.75;margin:9px 0;flex:1">{{ item.detail }}</p>
            <div class="evidence">{{ item.evidence }}</div>
            <div class="spread" style="margin-top:12px">
              <span class="tiny muted">AI 归纳 · {{ item.confidence }}置信</span>
              <span class="tag tag-soft">可追溯</span>
            </div>
          </div>
        </div>
      </div>

      <div v-if="!filtered.length" class="empty">当前分类暂无洞察，点击右上角运行 AI 洞察。</div>
    </template>

    <div v-if="toast" class="toast">{{ toast }}</div>
  </div>
</template>
