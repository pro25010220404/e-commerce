"""内容成片：TTS 配音、素材拼接与质检。

- ``TTSProvider`` 定义配音协议，默认 ``MockTTS`` 写入占位静音 WAV；
- 本机存在 ``ffmpeg`` 时提供最简拼接与占位视频渲染，失败自动回退 mock 资产；
- 无 ``ffmpeg`` 时只写占位资产，不阻塞测试与演示。
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import shutil
import subprocess
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.config import get_settings
from ..models import Content, User
from ..serializers import loads
from .compliance import check_content

logger = logging.getLogger(__name__)
settings = get_settings()
UPLOAD_ROOT = Path(settings.upload_dir)

# 1x1 透明 PNG，占位封面
_PLACEHOLDER_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


class TTSProvider(Protocol):
    """配音提供方协议：返回可访问的音频 URL。"""

    name: str

    def synthesize(self, text: str, *, voice: str = "zh-CN-female") -> str: ...


def _write_silence(path: Path, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(8000 * max(0.2, min(seconds, 5.0)))
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(b"\x00\x00" * frames)


class MockTTS:
    """Mock 配音：按文本哈希生成占位静音 WAV，重复文本复用同一文件。"""

    name = "mock-tts"

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root or UPLOAD_ROOT)

    def synthesize(self, text: str, *, voice: str = "zh-CN-female") -> str:
        content = str(text or "").strip() or "内容占位配音"
        digest = hashlib.sha1(f"{voice}:{content}".encode("utf-8")).hexdigest()[:16]
        target = self.root / "tts" / f"{digest}.wav"
        if not target.exists():
            _write_silence(target, seconds=len(content) / 12)
        return f"/uploads/tts/{target.name}"


def get_tts() -> TTSProvider:
    return MockTTS()


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _local_path(url_or_path: str) -> Path:
    """把 ``/uploads/...`` URL 映射到本地目录；普通路径原样返回。"""
    raw = str(url_or_path)
    if raw.startswith("/uploads/"):
        return UPLOAD_ROOT / raw[len("/uploads/") :]
    return Path(raw)


def concat_media(paths: list[str], output_url: str, *, ffmpeg_bin: str = "ffmpeg") -> str:
    """最简拼接：按顺序把多个音频文件拼成一个（需要 ffmpeg）。"""
    if not paths:
        raise ValueError("没有可拼接的媒体文件")
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg 不可用")
    output = _local_path(output_url)
    output.parent.mkdir(parents=True, exist_ok=True)
    list_file = output.with_suffix(".concat.txt")
    lines = []
    for path in paths:
        local = _local_path(path).resolve()
        lines.append("file '%s'" % str(local).replace("'", "'\\''"))
    list_file.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(output),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return output_url


def render_placeholder_video(cover_url: str, audio_url: str, output_url: str) -> str:
    """用静帧封面 + 配音生成占位 MP4（需要带 libx264 的 ffmpeg）。"""
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg 不可用")
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    cover = _local_path(cover_url)
    audio = _local_path(audio_url)
    output = _local_path(output_url)
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(cover),
            "-i",
            str(audio),
            "-shortest",
            "-vf",
            "scale=320:180",
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(output),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return output_url


def _write_cover(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_PLACEHOLDER_PNG)


def _scene_voiceovers(script: dict[str, Any], content: Content) -> list[str]:
    scenes = script.get("scenes") if isinstance(script, dict) else None
    lines: list[str] = []
    if isinstance(scenes, list):
        for scene in scenes:
            if not isinstance(scene, dict):
                continue
            text = str(scene.get("voiceover") or "").strip()
            if text:
                lines.append(text)
    if not lines:
        fallback = (content.hook or content.title or "内容占位口播").strip()
        lines.append(fallback)
    return lines


def produce_content(
    db: Session,
    *,
    content: Content,
    user: User | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """生成封面、配音与成片占位资产，执行质检并更新内容状态。"""
    if content is None:
        raise ValueError("content 不能为空")

    script = loads(content.script_json, {})
    voiceovers = _scene_voiceovers(script if isinstance(script, dict) else {}, content)

    tts = get_tts()
    audio_urls = [tts.synthesize(text) for text in voiceovers]

    base_url = f"/uploads/contents/{content.id}"
    cover_url = f"{base_url}/cover.png"
    _write_cover(_local_path(cover_url))

    has_ffmpeg = ffmpeg_available()
    audio_url = audio_urls[0]
    if has_ffmpeg and len(audio_urls) > 1:
        try:
            audio_url = concat_media(audio_urls, f"{base_url}/voiceover.wav")
        except Exception:  # noqa: BLE001 - 拼接失败回退首段配音，不阻塞成片
            logger.warning(
                "配音拼接失败，回退首段, content_id=%s",
                content.id,
                exc_info=True,
            )

    video_url = f"{base_url}/video.mock.json"
    if has_ffmpeg:
        try:
            video_url = render_placeholder_video(
                cover_url, audio_url, f"{base_url}/video.mp4"
            )
        except Exception:  # noqa: BLE001 - 编码失败写 mock 资产
            logger.warning(
                "占位视频渲染失败，写 mock 资产, content_id=%s",
                content.id,
                exc_info=True,
            )

    if video_url.endswith(".json"):
        manifest = {
            "content_id": content.id,
            "scenes": voiceovers,
            "audio_urls": audio_urls,
            "reason": "ffmpeg 不可用或渲染失败，输出 mock 资产",
        }
        manifest_path = _local_path(video_url)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    asset_urls: dict[str, Any] = {
        "cover": cover_url,
        "audio": audio_url,
        "audio_segments": audio_urls,
        "video": video_url,
        "tts_provider": tts.name,
        "ffmpeg": has_ffmpeg,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    content.asset_urls = json.dumps(asset_urls, ensure_ascii=False)
    if content.status in {"draft", "review"}:
        content.status = "review"

    qc = check_content(
        db,
        content=content,
        user=user,
        request_id=request_id,
        ip=ip,
    )

    record(
        db,
        user,
        "PRODUCE",
        "content",
        content.id,
        after={
            "asset_urls": asset_urls,
            "status": content.status,
            "qc_passed": qc["passed"],
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(content)
    logger.info(
        "内容成片完成, content_id=%s, scenes=%s, ffmpeg=%s, qc_passed=%s, status=%s",
        content.id,
        len(voiceovers),
        has_ffmpeg,
        qc["passed"],
        content.status,
    )
    return {
        "content_id": content.id,
        "asset_urls": asset_urls,
        "status": content.status,
        "qc": {
            "passed": qc["passed"],
            "risk_count": len(qc["risks"]),
            "version": qc["version"],
        },
    }
