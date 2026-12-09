<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'

interface SystemInfo {
  product: string
  version: string
  models: { task: string; model: string; provider: string; fallback: string }[]
  prompt_versions: { name: string; version: string; eval: number }[]
  data_sources: { name: string; mode: string; status: string }[]
  limits: { daily_video_budget_cents: number; max_scripts_per_request: number }
}

const info = ref<SystemInfo | null>(null)
const loading = ref(true)
const error = ref('')

async function load() {
  loading.value = true
  try {
    info.value = await api.get<SystemInfo>('/system/info')
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      index="08"
      eyebrow="System / 系统设置"
      title="工具、模型与边界"
      description="系统不隐藏 AI 的位置。每个模型、提示词版本、数据源和成本上限都在这里，方便团队知道什么能用、什么还需要人工。"
    >
      <template #actions>
        <button class="btn btn-sm" @click="load">刷新</button>
      </template>
    </PageHeader>

    <div v-if="loading" class="loading">Loading system info</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else-if="info">
      <div class="grid">
        <div class="col-4">
          <div class="card dark" style="height:100%">
            <div class="card-kicker">Design Principle</div>
            <div style="font-size:28px;font-weight:700;letter-spacing:-0.04em;line-height:1.1;margin-top:10px">
              Clarity<br />Order<br />Function
            </div>
            <div class="divider" style="background:rgba(252,251,247,.22)" />
            <p class="small" style="color:rgba(252,251,247,.66);line-height:1.8">
              网格、字体、层级、对齐、留白。界面不为装饰服务，为信息本身服务。
            </p>
            <div class="row" style="margin-top:14px">
              <span class="tag" style="border-color:#fcfbf7;color:#fcfbf7">SWISS STYLE</span>
              <span class="tag" style="border-color:#fcfbf7;color:#fcfbf7">12 COL</span>
            </div>
          </div>
        </div>

        <div class="col-8">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Product</div>
                <h3 class="card-title">{{ info.product }}</h3>
              </div>
              <span class="tag tag-red">{{ info.version }}</span>
            </div>
            <div class="grid">
              <div class="col-6">
                <div class="kv"><span>AI 生成</span><span>脚本 / 卖点 / 诊断</span></div>
                <div class="kv"><span>AI 理解</span><span>评论聚类 / 直播转写</span></div>
                <div class="kv"><span>人工负责</span><span>选版 / 价格 / 发布</span></div>
              </div>
              <div class="col-6">
                <div class="kv"><span>单条脚本上限</span><span>¥{{ (info.limits.daily_video_budget_cents / 100).toFixed(0) }} / 日</span></div>
                <div class="kv"><span>单次脚本数</span><span>{{ info.limits.max_scripts_per_request }} 版</span></div>
                <div class="kv"><span>数据隔离</span><span>按 merchant_id</span></div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">08</span><h2>模型与提示词</h2></div>
        <div class="meta">MODEL REGISTRY</div>
      </div>

      <div class="grid">
        <div class="col-7">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Models</div>
                <h3 class="card-title">当前能力</h3>
              </div>
              <span class="tag tag-soft">MOCK FIRST</span>
            </div>
            <div class="table-wrap">
              <table class="table">
                <thead><tr><th>任务</th><th>模型</th><th>来源</th><th>备用</th></tr></thead>
                <tbody>
                  <tr v-for="m in info.models" :key="m.task">
                    <td>{{ m.task }}</td>
                    <td class="mono small">{{ m.model }}</td>
                    <td><span class="tag tag-soft">{{ m.provider }}</span></td>
                    <td class="small muted">{{ m.fallback }}</td>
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
                <div class="card-kicker">Prompts</div>
                <h3 class="card-title">版本与评测</h3>
              </div>
            </div>
            <div v-for="p in info.prompt_versions" :key="p.name" style="padding:10px 0;border-bottom:1px solid var(--line-soft)">
              <div class="spread">
                <span class="mono small">{{ p.name }}</span>
                <span class="tag tag-red">{{ p.version }}</span>
              </div>
              <div class="bar" style="margin-top:8px"><span :style="{ width: `${p.eval * 100}%`, background: '#111' }" /></div>
              <div class="tiny muted" style="margin-top:3px">eval {{ (p.eval * 100).toFixed(0) }}%</div>
            </div>
          </div>
        </div>
      </div>

      <div class="section-head">
        <div><span class="index">09</span><h2>数据源</h2></div>
        <div class="meta">DEGRADATION READY</div>
      </div>

      <div class="grid">
        <div v-for="source in info.data_sources" :key="source.name" class="col-3">
          <div class="card">
            <div class="spread">
              <span class="tag" :class="source.status === 'ready' ? 'tag-red' : 'tag-soft'">{{ source.status }}</span>
              <span class="mono tiny muted">{{ source.mode }}</span>
            </div>
            <div style="font-weight:700;margin-top:10px">{{ source.name }}</div>
            <div class="tiny muted" style="margin-top:4px">接口不可用时走人工导入</div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
