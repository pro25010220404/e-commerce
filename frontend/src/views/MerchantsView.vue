<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, formatMoney, formatNumber, statusLabel } from '../api'
import type { Merchant } from '../types'
import PageHeader from '../components/PageHeader.vue'

const router = useRouter()
const merchants = ref<Merchant[]>([])
const loading = ref(true)
const error = ref('')
const query = ref('')
const showForm = ref(false)
const saving = ref(false)
const toast = ref('')

const form = reactive({
  name: '',
  category: '床品四件套',
  city: '',
  contact: '',
  store_url: '',
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    merchants.value = await api.get<Merchant[]>('/merchants')
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return merchants.value
  return merchants.value.filter((m) =>
    [m.name, m.category, m.city, m.contact].join(' ').toLowerCase().includes(q),
  )
})

const totalGmv = computed(() => merchants.value.reduce((sum, m) => sum + m.gmv_month, 0))
const avgScore = computed(() => {
  if (!merchants.value.length) return 0
  return Math.round(merchants.value.reduce((sum, m) => sum + m.score, 0) / merchants.value.length)
})

async function submit() {
  if (!form.name.trim()) return
  saving.value = true
  try {
    await api.post('/merchants', { ...form })
    showForm.value = false
    form.name = ''
    form.city = ''
    form.contact = ''
    form.store_url = ''
    toast.value = '商家已创建，进入诊断前请补齐商品与授权资料'
    setTimeout(() => (toast.value = ''), 3200)
    await load()
  } catch (e: any) {
    toast.value = e.message || '创建失败'
    setTimeout(() => (toast.value = ''), 3200)
  } finally {
    saving.value = false
  }
}

function open(row: Merchant) {
  router.push(`/merchants/${row.id}`)
}
</script>

<template>
  <div>
    <PageHeader
      index="02"
      eyebrow="Merchant Index / 商家"
      title="商家组合"
      description="不是签得越多越赚。先看诊断分、货盘和配合度，再决定是否接入。单商家收入占比控制在 30% 以内。"
    >
      <template #actions>
        <button class="btn btn-sm" @click="showForm = !showForm">{{ showForm ? '收起' : '新增商家' }}</button>
        <button class="btn btn-sm btn-dark" @click="load">刷新</button>
      </template>
    </PageHeader>

    <div class="grid" style="margin-bottom:20px">
      <div class="col-3">
        <div class="card">
          <div class="stat-label">In Operation</div>
          <div class="stat-value">{{ merchants.length }}<span class="stat-unit">家</span></div>
          <div class="stat-note">当前试点与在营商家</div>
        </div>
      </div>
      <div class="col-3">
        <div class="card">
          <div class="stat-label">Monthly GMV</div>
          <div class="stat-value">{{ (totalGmv / 10000).toFixed(1) }}<span class="stat-unit">万</span></div>
          <div class="stat-note">商家后台口径，待替换真实数据</div>
        </div>
      </div>
      <div class="col-3">
        <div class="card">
          <div class="stat-label">Avg. Score</div>
          <div class="stat-value">{{ avgScore }}<span class="stat-unit">分</span></div>
          <div class="stat-note">五维加权诊断</div>
        </div>
      </div>
      <div class="col-3">
        <div class="card red">
          <div class="stat-label" style="color:rgba(255,255,255,.7)">Concentration</div>
          <div class="stat-value">≤30<span class="stat-unit" style="color:rgba(255,255,255,.7)">%</span></div>
          <div class="stat-note" style="color:rgba(255,255,255,.7);border-color:rgba(255,255,255,.35)">单商家收入上限</div>
        </div>
      </div>
    </div>

    <div v-if="showForm" class="card" style="margin-bottom:20px">
      <div class="card-head">
        <div>
          <div class="card-kicker">New Merchant / 01</div>
          <h3 class="card-title">新增商家</h3>
        </div>
        <span class="tag tag-red">需授权</span>
      </div>
      <div class="grid">
        <div class="col-4">
          <div class="field">
            <label>商家名称</label>
            <input v-model="form.name" class="input" placeholder="例如：棉序家居" />
          </div>
        </div>
        <div class="col-4">
          <div class="field">
            <label>品类</label>
            <input v-model="form.category" class="input" placeholder="床品四件套" />
          </div>
        </div>
        <div class="col-4">
          <div class="field">
            <label>城市</label>
            <input v-model="form.city" class="input" placeholder="南通" />
          </div>
        </div>
        <div class="col-4">
          <div class="field">
            <label>联系人</label>
            <input v-model="form.contact" class="input" placeholder="周经理" />
          </div>
        </div>
        <div class="col-8">
          <div class="field">
            <label>店铺链接</label>
            <input v-model="form.store_url" class="input" placeholder="https://..." />
          </div>
        </div>
      </div>
      <div class="row row-end">
        <button class="btn btn-sm" @click="showForm = false">取消</button>
        <button class="btn btn-sm btn-red" :disabled="saving || !form.name.trim()" @click="submit">
          {{ saving ? '创建中…' : '创建商家' }}
        </button>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-kicker">Portfolio / 商家列表</div>
          <h3 class="card-title">{{ filtered.length }} 家商家</h3>
        </div>
        <input v-model="query" class="input" style="max-width:240px" placeholder="搜索名称 / 城市 / 联系人" />
      </div>

      <div v-if="loading" class="loading">Loading merchants</div>
      <div v-else-if="error" class="empty">{{ error }}</div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>#</th>
              <th>商家</th>
              <th>品类 / 城市</th>
              <th>诊断分</th>
              <th>月 GMV</th>
              <th>粉丝</th>
              <th>内容</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, i) in filtered" :key="row.id" class="clickable" @click="open(row)">
              <td class="num">{{ String(i + 1).padStart(2, '0') }}</td>
              <td>
                <div style="font-weight:700">{{ row.name }}</div>
                <div class="tiny muted" style="margin-top:2px">{{ row.contact }}</div>
              </td>
              <td>{{ row.category }}<div class="tiny muted">{{ row.city }}</div></td>
              <td>
                <div class="spread" style="gap:8px">
                  <span class="mono small">{{ row.score }}</span>
                  <div class="bar" style="width:74px"><span :style="{ width: `${row.score}%` }" /></div>
                </div>
              </td>
              <td class="num">{{ formatMoney(row.gmv_month) }}</td>
              <td class="num">{{ formatNumber(row.followers) }}</td>
              <td class="num">{{ row.content_count ?? 0 }}</td>
              <td>
                <span class="tag" :class="row.status === 'active' ? 'tag-red' : 'tag-soft'">{{ statusLabel(row.status) }}</span>
              </td>
            </tr>
            <tr v-if="!filtered.length">
              <td colspan="8" class="muted">没有匹配的商家</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="toast" class="toast">{{ toast }}</div>
  </div>
</template>
