from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MerchantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = "床品四件套"
    city: str = ""
    contact: str = ""
    store_url: str = ""


class InsightAnalyzeRequest(BaseModel):
    """评论洞察分析入参。

    示例：{"merchant_id": 1, "product_id": null}
    """

    merchant_id: int
    product_id: int | None = None


class InsightSplitItem(BaseModel):
    """拆分后的一条洞察。"""

    title: str = Field(..., min_length=1, max_length=160)
    detail: str = ""
    evidence: list[str] | str | None = None


class InsightUpdateRequest(BaseModel):
    """人工编辑、合并或拆分洞察。

    edit 示例：{"action": "edit", "title": "新标题", "evidence": ["原话"]}
    merge 示例：{"action": "merge", "merge_ids": [12, 13]}
    split 示例：{"action": "split", "split_items": [{"title": "结论A"}]}
    """

    action: Literal["edit", "merge", "split"] = "edit"
    kind: Literal["persona", "pain", "selling_point", "angle"] | None = None
    title: str | None = Field(None, min_length=1, max_length=160)
    detail: str | None = None
    evidence: list[str] | str | None = None
    confidence: Literal["高", "中", "低"] | None = None
    merge_ids: list[int] = Field(default_factory=list)
    split_items: list[InsightSplitItem] = Field(default_factory=list)


class ScriptGenerateRequest(BaseModel):
    merchant_id: int
    product_id: int | None = None
    objective: str = "卖点种草"
    tone: str = "真实、克制、不夸张"
    duration: int = 30


class ContentCreate(BaseModel):
    merchant_id: int
    product_id: int | None = None
    title: str
    hook: str = ""
    script: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    confidence: str = "中"
    ai_generated: bool = True
    cost_cents: int = 0


class ContentStatusUpdate(BaseModel):
    status: str


class EvidenceRef(BaseModel):
    """证据引用：类型 + 记录 ID，避免知识/评论 ID 重号时无法追溯。"""

    type: Literal["knowledge", "review"]
    id: int = Field(ge=1)


class ScriptScene(BaseModel):
    """脚本分镜：时间范围、画面、口播。"""

    range: str = Field(..., min_length=1, max_length=30, description="如 0-3s")
    visual: str = Field(..., min_length=1, description="画面描述")
    voiceover: str = Field(..., min_length=1, description="口播文案")


class ScriptVariant(BaseModel):
    """一版完整脚本；3 版之间钩子、人群与证明方式不同。"""

    label: str = Field(..., min_length=1, max_length=40)
    hook: str = Field(..., min_length=1, max_length=255)
    angle: str = Field(..., min_length=1, max_length=120)
    scenes: list[ScriptScene] = Field(..., min_length=1, max_length=12)
    duration: int = Field(30, ge=5, le=180)
    tone: str = "真实、克制、不夸张"
    objective: str = "卖点种草"
    selling_points: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: Literal["高", "中", "低"] = "中"
    cost_cents: int = Field(0, ge=0)
    ai_generated: bool = True
    model: str = Field(..., min_length=1, max_length=80)
    prompt_version: str = Field(..., min_length=1, max_length=40)
    input_refs: list[EvidenceRef] = Field(default_factory=list)
    qc: dict[str, Any] | None = None
    latency_ms: int | None = Field(None, ge=0)


class SellingPointGenerateRequest(BaseModel):
    """卖点卡生成入参。

    示例：{"merchant_id": 1, "product_id": 2}
    """

    merchant_id: int = Field(..., ge=1)
    product_id: int | None = Field(None, ge=1)


class SellingPointUpdate(BaseModel):
    """人工修正卖点卡；只更新传入字段。"""

    point: str | None = Field(None, min_length=1, max_length=255)
    persona: str | None = Field(None, max_length=120)
    scene: str | None = Field(None, max_length=120)
    proof: str | None = None
    status: Literal["active", "deleted"] | None = None


class ContentSaveRequest(BaseModel):
    """保存采纳的脚本，进入 review 待审。

    示例：{"merchant_id": 1, "product_id": 2, "variant": {...}}
    """

    merchant_id: int = Field(..., ge=1)
    product_id: int | None = Field(None, ge=1)
    title: str = Field("", max_length=200)
    content_type: Literal["video", "note"] = "video"
    variant: ScriptVariant


class ContentScriptUpdate(BaseModel):
    """人工修改脚本，服务端计算 human_edit_ratio。"""

    script: ScriptVariant
    title: str | None = Field(None, max_length=200)
    hook: str | None = Field(None, max_length=255)


class ContentFeedbackRequest(BaseModel):
    """采纳/拒绝脚本；拒绝时必须给出原因。"""

    accepted: bool
    reason: str = Field("", max_length=1000)


class PublishTaskCreate(BaseModel):
    """创建发布任务；AI 标识文案必填。

    示例：{"content_id": 12, "account": "棉序家居官方号", "mode": "L1",
           "scheduled_at": "2026-12-11T10:00:00Z",
           "ai_label_text": "本内容由 AI 辅助生成"}
    """

    content_id: int = Field(..., ge=1)
    account: str = Field(..., min_length=1, max_length=120)
    mode: Literal["L0", "L1", "L2"] = "L0"
    scheduled_at: datetime | None = None
    ai_label_text: str = Field(..., min_length=1, max_length=255)


class PublishTaskUpdate(BaseModel):
    """回填平台侧发布结果。"""

    platform_video_id: str | None = Field(None, max_length=100)
    filing_id: str | None = Field(None, max_length=100)
    published_at: datetime | None = None
    status: Literal["pending", "running", "succeeded", "failed"] | None = None


class QCCheckRequest(BaseModel):
    """合规质检入参：text 与 content_id 二选一。

    示例：{"text": "全网最低价，199 元到手"}
    示例：{"content_id": 12}
    """

    text: str | None = None
    content_id: int | None = Field(None, ge=1)


class LiveSessionCreate(BaseModel):
    """新建直播场次。

    示例：{"merchant_id": 1, "title": "换季床品专场", "started_at": "2026-12-10T12:00:00Z",
           "duration_min": 120, "recording_url": "https://cdn.example.com/live/1.mp4",
           "store_id": 1}
    """

    merchant_id: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=200)
    started_at: datetime | None = None
    duration_min: int = Field(120, ge=1, le=1440)
    recording_url: str = Field("", max_length=255)
    store_id: int | None = Field(None, ge=1)


class ClipReviewRequest(BaseModel):
    """人工复看切片：采纳或拒绝；拒绝必须填写原因。

    示例：{"status": "rejected", "reason": "价格口播不完整，含口误"}
    """

    status: Literal["approved", "rejected"]
    reason: str = Field("", max_length=500)


class ClipStatusUpdate(BaseModel):
    status: str


class ReviewImportRequest(BaseModel):
    """JSON 导入评论。

    示例：{"merchant_id": 1, "source": "douyin",
           "items": [{"text": "面料很舒服", "rating": 5, "source_id": "r-1"}]}
    """

    merchant_id: int
    source: str = "import"
    product_id: int | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)


class KnowledgeCreate(BaseModel):
    """新增知识条目。"""

    type: str = Field(..., min_length=1, max_length=30)
    title: str = Field("", max_length=200)
    content: str = Field(..., min_length=1)
    source: str = Field("manual", max_length=80)


class KnowledgeUpdate(BaseModel):
    """更新知识条目；content 变更时 version 自增并重建向量。"""

    type: str | None = Field(None, min_length=1, max_length=30)
    title: str | None = Field(None, max_length=200)
    content: str | None = Field(None, min_length=1)
    source: str | None = Field(None, max_length=80)
    status: str | None = Field(None, max_length=20)


class WeeklyReportGenerate(BaseModel):
    """生成周报。

    示例：{"merchant_id": 1, "week_start": "2026-12-07"}
    """

    merchant_id: int = Field(..., ge=1)
    week_start: date | None = Field(None, description="任意一天，服务端会归一到所在周的周一")


class PromptCreate(BaseModel):
    """新增提示词版本；同 name 的新版本会自动成为唯一 active 版本。

    示例：{"name": "script.generate", "version": 5, "category": "script",
           "content": "你是抖音家居内容编导……", "eval_score": 0.81}
    """

    name: str = Field(..., min_length=1, max_length=80)
    version: int = Field(1, ge=1)
    category: str = Field("", max_length=40)
    content: str = Field(..., min_length=1)
    eval_score: float | None = Field(None, ge=0, le=1)


class PromptUpdate(BaseModel):
    """更新提示词；status=active 时会自动停用同 name 的其他版本。

    示例：{"status": "active", "eval_score": 0.86}
    """

    name: str | None = Field(None, min_length=1, max_length=80)
    version: int | None = Field(None, ge=1)
    category: str | None = Field(None, max_length=40)
    content: str | None = Field(None, min_length=1)
    eval_score: float | None = Field(None, ge=0, le=1)
    status: Literal["active", "inactive"] | None = None
