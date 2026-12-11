<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { api, statusLabel, timeRange } from '../api'
import type { Clip, LiveSession } from '../types'
import PageHeader from '../components/PageHeader.vue'

const sessions = ref<LiveSession[]>([])
const selectedId = ref<number | null>(null)
const clips = ref<Clip[]>([])
const loading = ref(true)
const processing = ref(false)
const error = ref('')
const toast = ref('')

const selected = ref<LiveSession | null>(null)

async function loadSessions() {
  loading.value = true
  try {
    const current = selectedId.value
    sessions.value = await api.get<LiveSession[]>('/live/sessions')
    selectedId.value = sessions.value.some((s) => s.id === current) ? current : sessions.value[0]?.id ?? null
    selected.value = sessions.value.find((s) => s.id === selectedId.value) ?? null
    if (selectedId.value) await loadClips(selectedId.value)
  } catch (e: any) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadClips(id: number) {
  clips.value = await api.get<Clip[]>(`/live/sessions/${id}/clips`)
}

async function process() {
  if (!selectedId.value) return
  processing.value = true
  try {
    const result = await api.post<{ clips: Clip[] }>(`/live/sessions/${selectedId.value}/process`)
    clips.value = result.clips
    toast.value = `切片完成，共生成 ${result.clips.length} 条候选片段`
    setTimeout(() => (toast.value = ''), 3200)
    await loadSessions()
  } catch (e: any) {
    toast.value = e.message || '切片失败'
    setTimeout(() => (toast.value = ''), 3200)
  } finally {
    processing.value = false
  }
}

async function setStatus(clip: Clip, status: string) {
  try {
    await api.patch(`/live/clips/${clip.id}`, { status })
    clip.status = status
  } catch (e: any) {
    toast.value = e.message || '更新失败'
    setTimeout(() => (toast.value = ''), 3200)
  }
}

onMounted(loadSessions)
watch(selectedId, async (id) => {
  selected.value = sessions.value.find((s) => s.id === id) || null
  if (id) await loadClips(id)
})
</script>

<template>
  <div>
    <PageHeader
      index="06"
      eyebrow="Live Clipping / 直播切片"
      title="一场直播，拆成二十条"
      description="转写、分段、打分、裁切、字幕都由系统完成，人只负责复看和决定哪几条值得发。"
    >
      <template #actions>
        <button class="btn btn-sm" @click="loadSessions">刷新</button>
        <button class="btn btn-sm btn-red" :disabled="processing || !selectedId" @click="process">
          {{ processing ? '处理中…' : '重新切片 →' }}
        </button>
      </template>
    </PageHeader>

    <div v-if="loading" class="loading">Loading live sessions</div>
    <div v-else-if="error" class="empty">{{ error }}</div>

    <template v-else>
      <div class="grid">
        <div class="col-5">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Sessions / 直播场次</div>
                <h3 class="card-title">{{ sessions.length }} 场录像</h3>
              </div>
              <span class="tag tag-soft">Whisper</span>
            </div>
            <div
              v-for="s in sessions"
              :key="s.id"
              class="clickable"
              :style="{
                padding: '12px 0 12px 10px',
                borderBottom: '1px solid var(--line-soft)',
                borderLeft: s.id === selectedId ? '4px solid var(--blue)' : '4px solid transparent',
                cursor: 'pointer',
              }"
              @click="selectedId = s.id"
            >
              <div class="spread">
                <span class="tag" :class="s.id === selectedId ? 'tag-red' : 'tag-soft'">{{ statusLabel(s.status) }}</span>
                <span class="mono tiny muted">{{ s.duration_min }} MIN</span>
              </div>
              <div style="font-weight:700;margin-top:8px">{{ s.title }}</div>
              <div class="tiny muted" style="margin-top:3px">{{ s.merchant_name }} · {{ s.started_at?.slice(0, 10) }}</div>
              <div class="small muted" style="margin-top:6px">{{ s.clip_count }} 条候选切片</div>
            </div>
            <div v-if="!sessions.length" class="empty">暂无直播录像</div>
          </div>
        </div>

        <div class="col-7">
          <div class="card">
            <div class="card-head">
              <div>
                <div class="card-kicker">Candidates / 候选片段</div>
                <h3 class="card-title">{{ selected?.title || '选择一场直播' }}</h3>
              </div>
              <span class="tag tag-red">AI 打分排序</span>
            </div>

            <div v-if="!clips.length" class="empty">还没有切片。点击「重新切片」生成候选片段。</div>
            <div v-for="(clip, i) in clips" :key="clip.id" style="padding:14px 0;border-bottom:1px solid var(--line-soft)">
              <div class="spread" style="align-items:flex-start">
                <div style="flex:1">
                  <div class="row" style="gap:8px">
                    <span class="mono tiny muted">#{{ String(i + 1).padStart(2, '0') }}</span>
                    <span class="tag tag-red">SCORE {{ clip.score }}</span>
                    <span class="tag tag-soft">{{ statusLabel(clip.status) }}</span>
                  </div>
                  <div style="font-weight:700;margin-top:6px">{{ clip.reason }}</div>
                  <div class="mono tiny muted" style="margin-top:4px">{{ timeRange(clip.start_ms, clip.end_ms) }} · {{ clip.duration_s }} 秒</div>
                </div>
                <div class="row">
                  <button class="btn btn-sm" @click="setStatus(clip, 'approved')">采纳</button>
                  <button class="btn btn-sm" @click="setStatus(clip, 'rejected')">拒绝</button>
                </div>
              </div>
              <div class="bar" style="margin-top:10px"><span :style="{ width: `${clip.score}%`, background: clip.score > 85 ? '#1f4bff' : '#0f1115' }" /></div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <div v-if="toast" class="toast">{{ toast }}</div>
  </div>
</template>
