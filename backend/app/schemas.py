from typing import Any

from pydantic import BaseModel, Field


class MerchantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = "床品四件套"
    city: str = ""
    contact: str = ""
    store_url: str = ""


class InsightAnalyzeRequest(BaseModel):
    merchant_id: int
    product_id: int | None = None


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


class ClipStatusUpdate(BaseModel):
    status: str
