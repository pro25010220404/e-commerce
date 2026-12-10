"""直播语音转写。

``ASRProvider`` 统一输出 ``[{start_ms, end_ms, text}]``：

- 默认 ``MockASR``：按 session id 生成确定性转写，便于测试与演示；
- 安装 ``faster-whisper`` 后可切到本地 Whisper（``ASR_PROVIDER=faster_whisper``），
  不把重依赖写进 requirements。
"""
from __future__ import annotations

import logging
import random
import zlib
from typing import Protocol

from ..core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# 覆盖价格、优惠、商品、尺寸答疑、面料工艺等直播高频语义
_SENTENCES = [
    "这款 60 支长绒棉四件套今天到手价 299 元，先看面料再决定。",
    "1.8 米的床能铺吗？被套是 220×240，床单 245×250。",
    "现在拍下还有满减优惠券，限时到今晚十二点。",
    "活性印染工艺，色牢度 4 级以上，第一次洗有少量浮色是正常的。",
    "洗后会不会掉色？冷水单独洗，不要长时间浸泡。",
    "库存不多了，想要 1.5 米规格的抓紧拍。",
    "大家最关心的还是会不会起球，我拿刷子现场搓一下。",
    "这个四件套是纯棉的，贴身睡不闷，换季刚好用。",
    "原价 399，今天直播间券后 299，差价直接减。",
    "被套里面有固定带，被芯不会乱跑，铺床更平整。",
    "有姐妹问缩水吗？面料做过预缩水，30 度以下机洗没问题。",
    "尺寸怎么选？1.5 米床选 1.5 米规格，1.8 米床选 1.8 米规格。",
    "包边缝制走线很密，长期用不容易开线。",
    "喜欢奶白色的扣 1，喜欢雾蓝的扣 2，我看下哪个颜色多。",
    "今天下单送同色系枕套一对，数量有限先到先得。",
    "这个价格是限时秒杀，过点恢复原价，想拍的别犹豫。",
    "面料摸起来很软，不是那种滑溜溜的化纤感。",
    "洗完不缩水、不掉色，这两点我最看重。",
    "刚进来的新朋友，左上角点关注，优惠券在购物车。",
    "我们支持七天无理由，收到不满意可以直接退。",
]


class ASRProvider(Protocol):
    """转写协议：返回按时间排序的片段。"""

    name: str

    def transcribe(
        self,
        audio_path: str,
        *,
        session_id: int | None = None,
        duration_ms: int | None = None,
    ) -> list[dict]: ...


class MockASR:
    """确定性 Mock 转写：同一 session id 每次输出一致。"""

    name = "mock-asr"

    def transcribe(
        self,
        audio_path: str,
        *,
        session_id: int | None = None,
        duration_ms: int | None = None,
    ) -> list[dict]:
        seed = (
            int(session_id)
            if session_id is not None
            else zlib.crc32(str(audio_path or "live").encode("utf-8"))
        )
        rng = random.Random(seed)
        total = int(duration_ms or 120 * 60 * 1000)
        cursor = rng.randint(0, 3000)
        segments: list[dict] = []
        index = 0

        while cursor < total:
            length = rng.randint(7_000, 22_000)
            end = min(cursor + length, total)
            if end - cursor < 3_000:
                break
            text = _SENTENCES[(index + rng.randint(0, len(_SENTENCES) - 1)) % len(_SENTENCES)]
            # 偶尔连说两句，制造语义边界与提问密度差异
            if rng.random() < 0.18:
                extra = _SENTENCES[(index + 3) % len(_SENTENCES)]
                text = f"{text}{extra}"
            segments.append({"start_ms": cursor, "end_ms": end, "text": text})
            index += 1
            cursor = end + rng.choice([400, 600, 800, 1_100, 1_500, 2_000, 2_800, 3_500])

        return segments


class FasterWhisperASR:
    """可选本地 Whisper；只在安装 faster-whisper 且显式配置时使用。"""

    name = "faster-whisper"

    def __init__(self) -> None:
        from faster_whisper import WhisperModel  # 延迟导入，缺失时由 get_asr 回退

        self._model = WhisperModel("small", device="cpu", compute_type="int8")

    def transcribe(
        self,
        audio_path: str,
        *,
        session_id: int | None = None,
        duration_ms: int | None = None,
    ) -> list[dict]:
        segments, _info = self._model.transcribe(audio_path)
        return [
            {
                "start_ms": int(segment.start * 1000),
                "end_ms": int(segment.end * 1000),
                "text": str(segment.text or "").strip(),
            }
            for segment in segments
            if str(segment.text or "").strip()
        ]


def get_asr() -> ASRProvider:
    """按配置返回 ASR；faster-whisper 不可用时回退 Mock，不阻断流程。"""
    if settings.asr_provider == "faster_whisper":
        try:
            return FasterWhisperASR()
        except Exception:  # noqa: BLE001 - 可选依赖缺失或模型加载失败
            logger.warning(
                "faster-whisper 不可用，回退 MockASR",
                exc_info=True,
            )
    return MockASR()
