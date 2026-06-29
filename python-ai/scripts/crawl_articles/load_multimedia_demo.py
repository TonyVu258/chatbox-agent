"""Demo: Multimedia → unified JSON schema (text-bridge transformation).

Image  → Ollama vision caption (fallback: demo labels)
Audio  → faster-whisper transcript
Video  → merge transcript + frame caption (demo) OR ffmpeg + whisper if VIDEO_INPUT set

Run:
    docker compose run --rm python-ai python /app/scripts/crawl_articles/load_multimedia_demo.py

Env:
    MULTIMEDIA_DEMO_DIR — input folder (default: /data/demo/multimedia)
    OLLAMA_BASE_URL     — vision API (default: http://ollama:11434)
    OLLAMA_VISION_MODEL — e.g. llava (optional; uses fallback if missing)
    VIDEO_INPUT         — optional path to a real video file
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from multimedia_helpers import (
    DEMO_AUDIO_TEXT,
    caption_image_ollama,
    ensure_demo_assets,
    extract_video_audio,
    fallback_image_caption,
    transcribe_audio,
)


DEMO_DIR = Path(os.getenv("MULTIMEDIA_DEMO_DIR", "/data/demo/multimedia"))
OUTPUT_PATH = Path("/data/articles/raw_multimedia_demo.json")
SOURCE_TAG = "multimedia_demo"
OLLAMA_BASE = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "llava")
VIDEO_INPUT_RAW = os.getenv("VIDEO_INPUT", "").strip()

logger = logging.getLogger(__name__)


def _media_document(
    *,
    doc_id: str,
    title: str,
    media_type: str,
    media_path: str,
    body: str,
    extraction: str,
) -> dict:
    content = (
        f"Media type: {media_type}\n"
        f"Source file: {media_path}\n"
        f"Extraction: {extraction}\n\n"
        f"{body}"
    )
    return {
        "doc_id": doc_id,
        "url": "",
        "title": title[:200],
        "content": content,
        "lang": "en",
        "source_tag": SOURCE_TAG,
        "media_type": media_type,
        "media_path": media_path,
        "extraction_method": extraction,
    }


def process_image(image_path: Path) -> dict:
    caption = caption_image_ollama(image_path, OLLAMA_BASE, VISION_MODEL)
    extraction = f"ollama_vision:{VISION_MODEL}" if caption else "fallback_demo_labels"
    if not caption:
        caption = fallback_image_caption(image_path)
    return _media_document(
        doc_id=f"{SOURCE_TAG}_img_rag_pipeline",
        title="RAG pipeline diagram (image)",
        media_type="image",
        media_path=str(image_path),
        body=caption,
        extraction=extraction,
    )


def process_audio(audio_path: Path) -> dict:
    transcript = transcribe_audio(audio_path)
    return _media_document(
        doc_id=f"{SOURCE_TAG}_audio_rag_intro",
        title="RAG overview (audio)",
        media_type="audio",
        media_path=str(audio_path),
        body=transcript,
        extraction="faster_whisper:tiny.en",
    )


def process_video_demo(audio_doc: dict, image_doc: dict) -> dict:
    """Teach video path: merge audio transcript + frame caption (no ffmpeg required)."""
    audio_body = audio_doc["content"].split("\n\n", 1)[-1]
    image_body = image_doc["content"].split("\n\n", 1)[-1]
    merged = (
        "Video RAG demo — merged modalities:\n\n"
        "Audio track (transcript):\n"
        f"{audio_body}\n\n"
        "Sample frame (caption):\n"
        f"{image_body}\n\n"
        "Production: ffmpeg extracts audio + sample frames; "
        "Whisper + CLIP/vision model; dual or fused index."
    )
    return _media_document(
        doc_id=f"{SOURCE_TAG}_video_merged_demo",
        title="RAG overview (video merge demo)",
        media_type="video",
        media_path="synthetic:audio+image",
        body=merged,
        extraction="merge:whisper+vision",
    )


def process_video_file(video_path: Path) -> dict:
    wav_path = extract_video_audio(video_path)
    try:
        transcript = transcribe_audio(wav_path)
    finally:
        wav_path.unlink(missing_ok=True)
    return _media_document(
        doc_id=f"{SOURCE_TAG}_video_{video_path.stem}",
        title=f"Video transcript ({video_path.name})",
        media_type="video",
        media_path=str(video_path),
        body=transcript,
        extraction="ffmpeg_audio+faster_whisper:tiny.en",
    )


def build_payload(docs: list[dict], demo_dir: Path) -> dict:
    return {
        "source": SOURCE_TAG,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "input_dir": str(demo_dir),
        "pipeline_note": (
            "Multimedia → text bridge: captions/transcripts join the same "
            "raw_*.json schema as HTML/CSV/PDF before chunking."
        ),
        "reference_audio_script": DEMO_AUDIO_TEXT,
        "documents": docs,
    }


def save_payload(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    logger.info("[END] save_payload path=%s size=%d", path, path.stat().st_size)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        image_path, audio_path = ensure_demo_assets(DEMO_DIR)
        docs = [process_image(image_path), process_audio(audio_path)]
        docs.append(process_video_demo(docs[1], docs[0]))

        if VIDEO_INPUT_RAW:
            video_path = Path(VIDEO_INPUT_RAW)
            if video_path.exists():
                docs.append(process_video_file(video_path))
            else:
                logger.warning("[SKIP] VIDEO_INPUT not found: %s", video_path)

        save_payload(build_payload(docs, DEMO_DIR), OUTPUT_PATH)

        print("\nMultimedia transformation complete.")
        print(f"  Input dir: {DEMO_DIR}")
        print(f"  Output   : {OUTPUT_PATH} ({len(docs)} documents)")
        for doc in docs:
            print(f"\n  — {doc['title']} [{doc['media_type']}]")
            print(f"    extraction: {doc['extraction_method']}")
            preview = doc["content"].split("\n\n", 1)[-1][:200]
            print(f"    preview: {preview}...")
        return 0
    except Exception as exc:
        logger.error("[ERROR] main %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
