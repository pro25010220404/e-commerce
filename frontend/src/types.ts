export interface Kpi {
  label: string
  value: number
  unit: string
  note: string
}

export interface Merchant {
  id: number
  name: string
  category: string
  city: string
  contact: string
  store_url: string
  status: string
  score: number
  scores: {
    content: number
    product: number
    conversion: number
    fulfillment: number
    compliance: number
  }
  gmv_month: number
  followers: number
  content_count?: number
  product_count?: number
}

export interface Product {
  id: number
  merchant_id: number
  name: string
  sku: string
  price: number
  cost: number
  commission_rate: number
  stock: number
  selling_points: string[]
  status: string
}

export interface Insight {
  id: number
  merchant_id: number
  product_id: number | null
  kind: 'persona' | 'pain' | 'selling_point' | 'angle'
  title: string
  detail: string
  evidence: string
  confidence: string
  source_count: number
  created_at?: string
}

export interface Scene {
  range: string
  visual: string
  voiceover: string
}

export interface ScriptVariant {
  label: string
  hook: string
  angle: string
  scenes: Scene[]
  duration: number
  tone: string
  objective: string
  selling_points: string[]
  evidence: string[]
  confidence: string
  cost_cents: number
  ai_generated: boolean
  model: string
}

export interface Content {
  id: number
  merchant_id: number
  product_id: number | null
  title: string
  content_type: string
  hook: string
  status: string
  script: Partial<ScriptVariant>
  evidence: string[]
  confidence: string
  ai_generated: boolean
  cost_cents: number
  created_at?: string
  published_at?: string | null
  merchant_name?: string
  plays?: number
  gmv?: number
}

export interface Clip {
  id: number
  session_id: number
  start_ms: number
  end_ms: number
  score: number
  reason: string
  status: string
  duration_s: number
}

export interface LiveSession {
  id: number
  merchant_id: number
  title: string
  started_at: string
  duration_min: number
  status: string
  clip_count: number
  merchant_name?: string
}

export interface WeeklyMetric {
  date: string
  gmv: number
  plays: number
}

export interface DashboardData {
  kpis: Kpi[]
  weekly: WeeklyMetric[]
  top_contents: Content[]
  pipeline: { status: string; label: string; count: number }[]
  activity: { id: number; title: string; merchant: string; status: string; confidence: string; created_at: string }[]
  meta: { insight_count: number; content_count: number; merchant_count: number; model: string }
}

export interface Diagnosis {
  overall: number
  dimensions: { key: string; label: string; score: number }[]
  recommendations: { priority: string; text: string }[]
  model: string
}

export interface WeeklyReport {
  period: { start: string; end: string }
  metrics: {
    plays: number
    likes: number
    followers: number
    orders: number
    gmv: number
    contents: number
    sessions: number
  }
  by_merchant: { id: number; name: string; gmv: number; plays: number; orders: number }[]
  top_contents: Content[]
  summary: string
  next_actions: string[]
}
