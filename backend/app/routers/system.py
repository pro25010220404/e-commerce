from fastapi import APIRouter

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/info")
def info():
    return {
        "product": "研选社 AI 内容生产与运营系统",
        "version": "0.1.0-mvp",
        "models": [
            {"task": "脚本/卖点生成", "model": "mock-script-v1", "provider": "mock", "fallback": "Claude / Qwen"},
            {"task": "评论洞察", "model": "mock-insight-v1", "provider": "mock", "fallback": "bge-m3 + LLM"},
            {"task": "直播切片打分", "model": "rule-v1", "provider": "rules", "fallback": "LightGBM"},
            {"task": "语音转写", "model": "faster-whisper", "provider": "local", "fallback": "cloud ASR"},
        ],
        "prompt_versions": [
            {"name": "insight.extract", "version": "v3", "eval": 0.82},
            {"name": "script.generate", "version": "v4", "eval": 0.78},
            {"name": "compliance.check", "version": "v2", "eval": 0.95},
        ],
        "data_sources": [
            {"name": "抖店后台", "mode": "manual-import", "status": "ready"},
            {"name": "抖音开放平台", "mode": "api", "status": "pending"},
            {"name": "直播录像", "mode": "upload", "status": "ready"},
            {"name": "评论/问答", "mode": "excel", "status": "ready"},
        ],
        "limits": {"daily_video_budget_cents": 3000, "max_scripts_per_request": 3},
    }
