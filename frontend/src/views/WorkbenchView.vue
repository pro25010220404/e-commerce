<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import type { Content, Merchant, Product, ScriptVariant } from '../types'
import PageHeader from '../components/PageHeader.vue'

const route = useRoute()
const router = useRouter()
const merchants = ref<Merchant[]>([])
const products = ref<Product[]>([])
const merchantId = ref<number | null>(null)
const productId = ref<number | null>(null)
const objective = ref('卖点种草')
const tone = ref('真实、克制')
const duration = ref(30)
const variants = ref<ScriptVariant[]>([])
const loading = ref(true)
const generating = ref(false)
const adopting = ref<number | null>(null)
const error = ref('')
const toast = ref('')

const selectedMerchant = computed(() => merchants.value.find((m) => m.id === merchantId.value))
const selectedProduct = computed(() => products.value.find((p) => p.id === productId.value))

async function loadMerchants() {
  loading.value = true
  try {
    merchants.value = await api.get<Merchant[]>('/merchants')
    const queryId = Number(route.query.merchant)
    merchantId.value = merchants.value.find((m) => m.id === queryId)?.id ?? merchants.value[0]?.id ?? null
    if (merchantId.value) await loadProducts(merchantId.value)
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadProducts(id: number) {
  const detail = await api.get<Merchant & { products: Product[] }>(`/merchants/${id}`)
  products.value = detail.products || []
  productId.value = products.value[0]?.id ?? null
  variants.value = []
}

async function generate() {
  if (!merchantId.value || !productId.value) return
  generating.value = true
  variants.value = []
  try {
    const result = await api.post<{ variants: ScriptVariant[] }>('/contents/generate', {
      merchant_id: merchantId.value,
      product_id: productId.value,
      objective: objective.value,
      tone: tone.value,
      duration: duration.value,
    })
    variants.value = result.variants
  } catch (e: any) {
    toast.value = e.message || '生成失败'
    setTimeout(() => (toast.value = ''), 3200)
  } finally {
    generating.value = false
  }
}

async function adopt(variant: ScriptVariant, index: number) {
  if (!merchantId.value || !selectedProduct.value) return
  adopting.value = index
  try {
    await api.post<Content>('/contents', {
      merchant_id: merchantId.value,
      product_id: selectedProduct.value.id,
      title: `${selectedProduct.value.name}｜${variant.label}`,
      hook: variant.hook,
      script: variant,
      evidence: variant.evidence,
      confidence: variant.confidence,
      ai_generated: true,
      cost_cents: variant.cost_cents,
    })
    toast.value = '已采纳，内容进入「待审」队列'
    setTimeout(() => (toast.value = ''), 3200)
  } catch (e: any) {
    toast.value = e.message || '采纳失败'
    setTimeout(() => (toast.value = ''), 3200)
  } finally {
    adopting.value = null
  }
}

onMounted(loadMerchants)
watch(merchantId, async (id) => {
  if (id) await loadProducts(id)
})
</script>

<template>
  <div>
    <PageHeader
      index="04"
      eyebrow="Content Workbench / 内容工作台"
      title="一次生成，三版可选"
      description="AI 只做初稿。每个版本都标出钩子、依据、置信度和成本，人工选版后再进入成片与质检。"
    >
      <template #actions>
        <button class="btn btn-sm" @click="router.push('/merchants')">商家档案</button>
        <button class="btn btn-sm btn-dark" :disabled="generating" @click="generate">
          {{ generating ? '生成中…' : '生成 3 版脚本 →' }}
        </button>
      </template>
    </PageHeader>

    <div v-if="loading" class="loading">Loading workbench</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else>
      <div class="card dark" style="margin-bottom:20px">
        <div class="spread" style="flex-wrap:wrap">
          <div class="row" style="gap:20px">
            <div><span class="card-kicker">Step 01</span><div class="small" style="color:#fcfbf7">Brief</div></div>
            <span class="mono" style="color:rgba(252,251,247,.35)">→</span>
            <div><span class="card-kicker">Step 02</span><div class="small" style="color:#fcfbf7">Generate</div></div>
            <span class="mono" style="color:rgba(252,251,247,.35)">→</span>
            <div><span class="card-kicker">Step 03</span><div class="small" style="color:#fcfbf7">Human Review</div></div>
            <span class="mono" style="color:rgba(252,251,247,.35)">→</span>
            <div><span class="card-kicker">Step 04</span><div class="small" style="color:#fcfbf7">Produce</div></div>
          </div>
          <span class="tag" style="border-color:#fcfbf7;color:#fcfbf7">HUMAN IN THE LOOP</span>
        </div>
      </div>

      <div class="grid">
        <div class="col-12">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Brief / 输入</div>
                <h3 class="card-title">告诉系统：给谁看、卖什么、怎么讲</h3>
              </div>
              <span class="tag tag-red">AI 生成</span>
            </div>
            <div class="grid">
              <div class="col-3">
                <div class="field">
                  <label>商家</label>
                  <select v-model.number="merchantId" class="select">
                    <option v-for="m in merchants" :key="m.id" :value="m.id">{{ m.name }}</option>
                  </select>
                </div>
              </div>
              <div class="col-3">
                <div class="field">
                  <label>商品</label>
                  <select v-model.number="productId" class="select">
                    <option v-for="p in products" :key="p.id" :value="p.id">{{ p.name }}</option>
                  </select>
                </div>
              </div>
              <div class="col-2">
                <div class="field">
                  <label>目标</label>
                  <select v-model="objective" class="select">
                    <option>卖点种草</option>
                    <option>直播引流</option>
                    <option>避坑科普</option>
                    <option>场景搭配</option>
                  </select>
                </div>
              </div>
              <div class="col-2">
                <div class="field">
                  <label>语气</label>
                  <select v-model="tone" class="select">
                    <option>真实、克制</option>
                    <option>专业、参数</option>
                    <option>轻松、口语</option>
                  </select>
                </div>
              </div>
              <div class="col-2">
                <div class="field">
                  <label>时长</label>
                  <select v-model.number="duration" class="select">
                    <option :value="15">15 秒</option>
                    <option :value="30">30 秒</option>
                    <option :value="60">60 秒</option>
                  </select>
                </div>
              </div>
            </div>
            <div class="row row-end">
              <span class="tiny muted">模型 mock-script-v1 · 提示词 v4 · 单次最多 3 版</span>
              <button class="btn btn-sm btn-red" :disabled="generating || !productId" @click="generate">
                {{ generating ? '生成中…' : '生成脚本' }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">05</span><h2>AI 输出</h2></div>
        <div class="meta">{{ variants.length ? `${variants.length} VARIANTS · 待人工选版` : 'WAITING FOR BRIEF' }}</div>
      </div>

      <div v-if="generating" class="loading">Generating scripts</div>
      <div v-else-if="!variants.length" class="empty">
        选择商家和商品，点击「生成脚本」。生成结果会在这里显示三版不同钩子的脚本。
      </div>
      <div v-else class="script-grid">
        <article v-for="(v, i) in variants" :key="v.label" class="script-card">
          <div class="script-head">
            <div>
              <div class="script-label">{{ v.label }}</div>
              <h3 class="script-hook">{{ v.hook }}</h3>
            </div>
            <span class="tag" :class="v.confidence === '高' ? 'tag-red' : 'tag-soft'">{{ v.confidence }}置信</span>
          </div>
          <div class="script-body">
            <p class="small muted" style="margin:0 0 10px">{{ v.angle }}</p>
            <div v-for="scene in v.scenes" :key="scene.range" class="scene">
              <div class="scene-time">{{ scene.range }}</div>
              <div class="scene-text">
                <strong>{{ scene.visual }}</strong>
                {{ scene.voiceover }}
              </div>
            </div>
            <div style="margin-top:10px">
              <span v-for="point in v.selling_points" :key="point" class="tag tag-soft" style="margin:2px 4px 2px 0">{{ point }}</span>
            </div>
            <div class="evidence" style="margin-top:12px">{{ v.evidence.join('；') }}</div>
          </div>
          <div class="script-foot">
            <span class="tiny muted">¥{{ (v.cost_cents / 100).toFixed(2) }} · {{ v.model }}</span>
            <button class="btn btn-sm btn-dark" :disabled="adopting === i" @click="adopt(v, i)">
              {{ adopting === i ? '提交中…' : '采纳 →' }}
            </button>
          </div>
        </article>
      </div>
    </template>

    <div v-if="toast" class="toast">{{ toast }}</div>
  </div>
</template>
