"""Helpers for multimedia → text bridge (image caption, audio transcript)."""
from __future__ import annotations

import base64
import importlib
import logging
import subprocess
import tempfile
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

DEMO_IMAGE_NAME = "rag_pipeline.png"
DEMO_AUDIO_NAME = "rag_intro.mp3"
DEMO_AUDIO_TEXT = (
    "Retrieval augmented generation combines search with language models. "
    "The pipeline retrieves relevant documents, then the LLM synthesizes an answer."
)


def ensure_demo_assets(demo_dir: Path) -> tuple[Path, Path]:
    """Create demo image + speech audio if missing. Returns (image_path, audio_path)."""
    logger.info("[START] ensure_demo_assets dir=%s", demo_dir)
    demo_dir.mkdir(parents=True, exist_ok=True)
    image_path = demo_dir / DEMO_IMAGE_NAME
    audio_path = demo_dir / DEMO_AUDIO_NAME

    if not image_path.exists():
        _create_demo_image(image_path)
    if not audio_path.exists():
        _create_demo_audio(audio_path)

    logger.info("[END] ensure_demo_assets image=%s audio=%s", image_path, audio_path)
    return image_path, audio_path


def _create_demo_image(path: Path) -> None:
    """PNG with visible labels — fallback caption works without a vision model."""
    image_mod = importlib.import_module("PIL.Image")
    draw_mod = importlib.import_module("PIL.ImageDraw")
    font_mod = importlib.import_module("PIL.ImageFont")

    img = image_mod.new("RGB", (640, 360), color=(24, 32, 48))
    draw = draw_mod.Draw(img)
    font = font_mod.load_default()
    lines = (
        "RAG Data Pipeline",
        "Retrieve → Augment → Generate",
        "Multimedia demo: image → text caption",
    )
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=(230, 240, 255), font=font)
        y += 36
    img.save(path, format="PNG")
    logger.info("[END] _create_demo_image path=%s", path)


def _create_demo_audio(path: Path) -> None:
    """MP3 via gTTS — needs network on first run."""
    try:
        gtts_mod = importlib.import_module("gtts")
        gTTS = gtts_mod.gTTS
    except ImportError as exc:
        raise RuntimeError("gTTS not installed; run pip install gtts") from exc

    logger.info("[START] _create_demo_audio path=%s", path)
    gTTS(text=DEMO_AUDIO_TEXT, lang="en").save(str(path))
    logger.info("[END] _create_demo_audio path=%s", path)


def fallback_image_caption(path: Path) -> str:
    """Use file metadata + known demo labels when vision model is unavailable."""
    image_mod = importlib.import_module("PIL.Image")

    with image_mod.open(path) as img:
        size = img.size
        width, height = (size[0], size[1]) if len(size) >= 2 else (0, 0)
    return (
        f"Diagram titled 'RAG Data Pipeline' showing the flow "
        f"Retrieve, Augment, Generate. File {path.name} ({width}x{height} pixels)."
    )


def caption_image_ollama(
    path: Path,
    base_url: str,
    model: str,
    timeout_s: float = 120.0,
) -> str | None:
    """Call Ollama vision chat. Returns None if model missing or request fails."""
    logger.info("[START] caption_image_ollama path=%s model=%s", path, model)
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    payload = {
        "model": model,
        "stream": False,
        "messages": [{
            "role": "user",
            "content": "Describe this image in 2-3 sentences for a search index.",
            "images": [b64],
        }],
    }
    try:
        with httpx.Client(timeout=timeout_s) as client:
            resp = client.post(f"{base_url.rstrip('/')}/api/chat", json=payload)
            if resp.status_code != 200:
                logger.warning("[ERROR] caption_image_ollama status=%s", resp.status_code)
                return None
            data = resp.json()
            message = data.get("message")
            if not isinstance(message, dict):
                return None
            raw = message.get("content")
            if not isinstance(raw, str):
                return None
            text = raw.strip()
            if not text:
                return None
            logger.info("[END] caption_image_ollama chars=%d", len(text))
            return text
    except Exception as exc:
        logger.warning("[ERROR] caption_image_ollama %s", exc)
        return None


def transcribe_audio(path: Path, model_size: str = "tiny.en") -> str:
    """Whisper speech-to-text via faster-whisper (CPU-friendly tiny model)."""
    logger.info("[START] transcribe_audio path=%s model=%s", path, model_size)
    try:
        whisper_mod = importlib.import_module("faster_whisper")
        WhisperModel = whisper_mod.WhisperModel
    except ImportError as exc:
        raise RuntimeError("faster-whisper not installed") from exc

    whisper = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _info = whisper.transcribe(str(path), beam_size=1)
    text = " ".join(
        seg.text.strip()
        for seg in segments
        if isinstance(seg.text, str) and seg.text.strip()
    )
    if not text:
        raise ValueError(f"empty transcript for {path}")
    logger.info("[END] transcribe_audio chars=%d", len(text))
    return text


def extract_video_audio(path: Path) -> Path:
    """Extract audio track to a temp WAV via ffmpeg. Caller deletes temp file."""
    logger.info("[START] extract_video_audio path=%s", path)
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    out = Path(tmp.name)
    cmd = [
        "ffmpeg", "-y", "-i", str(path),
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
        str(out),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        out.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed: {result.stderr[:300]}")
    logger.info("[END] extract_video_audio out=%s", out)
    return out
