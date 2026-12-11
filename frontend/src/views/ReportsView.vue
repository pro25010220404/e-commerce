<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, formatMoney, formatNumber } from '../api'
import type { Merchant, WeeklyReport } from '../types'
import PageHeader from '../components/PageHeader.vue'

const merchants = ref<Merchant[]>([])
const merchantId = ref<number | 'all'>('all')
const report = ref<WeeklyReport | null>(null)
const loading = ref(true)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const suffix = merchantId.value === 'all' ? '' : `?merchant_id=${merchantId.value}`
    report.value = await api.get<WeeklyReport>(`/reports/weekly${suffix}`)
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    merchants.value = await api.get<Merchant[]>('/merchants')
  } catch {
    // ignore; report still loads
  }
  await load()
})

watch(merchantId, load)

const maxMerchantGmv = computed(() => Math.max(1, ...(report.value?.by_merchant || []).map((m) => m.gmv)))
</script>

<template>
  <div>
    <PageHeader
      index="07"
      eyebrow="Weekly Report / 周报"
      title="用数据决定下周拍什么"
      description="播放、涨粉、成交、退货放在一张表里。AI 给出总结和下一步建议，但最终由人确认后发给商家。"
    >
      <template #actions>
        <select v-model="merchantId" class="select" style="min-width:180px">
          <option value="all">全部商家</option>
          <option v-for="m in merchants" :key="m.id" :value="m.id">{{ m.name }}</option>
        </select>
        <button class="btn btn-sm" @click="load">刷新</button>
      </template>
    </PageHeader>

    <div v-if="loading" class="loading">Loading report</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else-if="report">
      <div class="focus-band">
        <div class="focus-main">
          <div>
            <div class="focus-kicker">核心结果 / 本周 GMV</div>
            <div class="focus-value">{{ formatMoney(report.metrics.gmv) }}</div>
            <div class="focus-sub">含退货前口径 · {{ report.period.start }} — {{ report.period.end }}</div>
          </div>
          <span class="focus-sub">下周动作见下方 AI 总结</span>
        </div>
        <div class="focus-metrics">
          <div class="focus-metric">
            <span>播放量</span>
            <strong>{{ formatNumber(report.metrics.plays) }}</strong>
            <small>近 7 天</small>
          </div>
          <div class="focus-metric">
            <span>有效成交</span>
            <strong>{{ report.metrics.orders }}<em>单</em></strong>
            <small>不含退款</small>
          </div>
          <div class="focus-metric">
            <span>净增粉丝</span>
            <strong>+{{ formatNumber(report.metrics.followers) }}</strong>
            <small>内容带来的自然增长</small>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">07</span><h2>商家对比</h2></div>
        <div class="meta">{{ report.period.start }} — {{ report.period.end }}</div>
      </div>

      <div class="grid">
        <div class="col-7">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">By Merchant</div>
                <h3 class="card-title">GMV 贡献</h3>
              </div>
              <span class="tag tag-soft">7 DAYS</span>
            </div>
            <div v-for="m in report.by_merchant" :key="m.id" style="margin-bottom:16px">
              <div class="spread" style="margin-bottom:5px">
                <span class="small">{{ m.name }}</span>
                <span class="mono small">{{ formatMoney(m.gmv) }}</span>
              </div>
              <div class="bar"><span :style="{ width: `${(m.gmv / maxMerchantGmv) * 100}%`, background: '#1f4bff' }" /></div>
              <div class="tiny muted" style="margin-top:4px">播放 {{ formatNumber(m.plays) }} · 成交 {{ m.orders }} 单</div>
            </div>
          </div>
        </div>

        <div class="col-5">
          <div class="card" style="height:100%">
            <div class="card-head">
              <div>
                <div class="card-kicker">AI Summary / 需人工确认</div>
                <h3 class="card-title">本周总结</h3>
              </div>
              <span class="tag tag-red">AI</span>
            </div>
            <p class="small muted" style="line-height:1.8">{{ report.summary }}</p>
            <div class="divider" />
            <div class="card-kicker" style="margin-bottom:8px">Next Actions</div>
            <div v-for="(action, i) in report.next_actions" :key="i" class="row" style="align-items:flex-start;gap:8px;margin-bottom:8px">
              <span class="mono tiny red">{{ String(i + 1).padStart(2, '0') }}</span>
              <span class="small muted" style="line-height:1.6">{{ action }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">08</span><h2>TOP 内容</h2></div>
        <div class="meta">按播放排序</div>
      </div>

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
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in report.top_contents" :key="row.id">
                <td class="num">{{ String(i + 1).padStart(2, '0') }}</td>
                <td style="font-weight:700">{{ row.title }}</td>
                <td>{{ row.merchant_name }}</td>
                <td class="num">{{ formatNumber(row.plays || 0) }}</td>
                <td class="num">{{ formatMoney(row.gmv || 0) }}</td>
              </tr>
              <tr v-if="!report.top_contents.length">
                <td colspan="5" class="muted">暂无已发布内容</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
