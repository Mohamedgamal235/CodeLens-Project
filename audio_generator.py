"""
Text-to-speech narration for slide decks and architecture explainers.

Supports local gTTS (lightweight), optional Bark/TTS pipeline, and remote
Kaggle TTS via the model server when LLM_PROVIDER=kaggle.
"""

from __future__ import annotations

import base64
import logging
import re
import socket
from pathlib import Path
from typing import List, Optional

from config import get_settings, LLM_PROVIDER, NETWORK_MODE

logger = logging.getLogger(__name__)

_tts_pipeline = None

# Hard ceiling on any single internet-dependent TTS attempt. gTTS in
# particular does not expose a timeout parameter and will otherwise hang on
# the underlying socket for a very long time when there's no network route
# out (e.g. air-gapped deployments), which is what was causing the "slides
# with narration" requests to hang and eventually time out.
_NETWORK_TTS_TIMEOUT_SECONDS = 15

# Per-call character ceilings for each backend. Narration text longer than
# this used to just get silently cut off (text[:1500]) no matter how long
# the deck actually was, so a 100-slide deck's narration audio only ever
# covered its first slide or two. Now the full narration text is split into
# multiple chunks at sentence boundaries, each is synthesized separately,
# and the resulting audio is concatenated into one file.
_GTTS_MAX_CHARS = 1500
_KAGGLE_MAX_CHARS = 1500
_BARK_MAX_CHARS = 480


def _split_into_chunks(text: str, max_chars: int) -> List[str]:
    """Splits text into <= max_chars pieces, breaking on sentence
    boundaries where possible so each TTS call gets clean, complete
    sentences instead of being cut off mid-word."""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: List[str] = []
    current = ""

    for sentence in sentences:
        if not sentence:
            continue
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)
        if len(sentence) <= max_chars:
            current = sentence
        else:
            # A single "sentence" is itself too long (e.g. no punctuation):
            # hard-split it.
            for i in range(0, len(sentence), max_chars):
                chunks.append(sentence[i : i + max_chars])
            current = ""

    if current:
        chunks.append(current)

    return chunks


def _generate_via_kaggle_segment(text: str, settings) -> Optional[bytes]:
    if not settings.kaggle_base_url:
        return None

    try:
        # NOTE: kaggle_client.py lives at the project root, not in a `core`
        # package (that import used to raise ModuleNotFoundError on every
        # call, silently disabling Kaggle TTS and wasting time before
        # falling through to gTTS/Bark).
        from kaggle_client import KaggleModelClient

        client = KaggleModelClient(settings.kaggle_base_url)
        response = client.session.post(
            f"{client.base_url}/api/tts",
            json={"text": text[:_KAGGLE_MAX_CHARS]},
            timeout=120,
        )
        response.raise_for_status()
        data = response.json()
        audio_b64 = data.get("audio_b64", "")
        if not audio_b64:
            return None
        return base64.b64decode(audio_b64)
    except Exception as exc:
        logger.warning("Kaggle TTS segment failed: %s", exc)
        return None


def _generate_via_kaggle(text: str, output_path: Path) -> bool:
    settings = get_settings()
    if not settings.kaggle_base_url:
        return False

    chunks = _split_into_chunks(text, _KAGGLE_MAX_CHARS)
    audio_parts = []
    for chunk in chunks:
        part = _generate_via_kaggle_segment(chunk, settings)
        if part is None:
            return False
        audio_parts.append(part)

    if not audio_parts:
        return False

    output_path.write_bytes(b"".join(audio_parts))
    return True


def _generate_via_gtts_segment(text: str) -> Optional[bytes]:
    try:
        from gtts import gTTS
        import io

        previous_timeout = socket.getdefaulttimeout()
        socket.setdefaulttimeout(_NETWORK_TTS_TIMEOUT_SECONDS)
        try:
            tts = gTTS(text=text[:_GTTS_MAX_CHARS], lang="en")
            buffer = io.BytesIO()
            tts.write_to_fp(buffer)
            return buffer.getvalue()
        finally:
            socket.setdefaulttimeout(previous_timeout)
    except Exception as exc:
        logger.warning("gTTS segment failed: %s", exc)
        return None


def _generate_via_gtts(text: str, output_path: Path) -> bool:
    if NETWORK_MODE == "air-gapped":
        # gTTS always requires an outbound call to Google Translate's TTS
        # endpoint. In air-gapped mode there is no network route, so skip it
        # immediately instead of waiting on a socket that will never connect.
        logger.info("Skipping gTTS: NETWORK_MODE is air-gapped.")
        return False

    chunks = _split_into_chunks(text, _GTTS_MAX_CHARS)
    audio_parts = []
    for chunk in chunks:
        part = _generate_via_gtts_segment(chunk)
        if part is None:
            return False
        audio_parts.append(part)

    if not audio_parts:
        return False

    # gTTS/mp3 segments generated back-to-back concatenate cleanly into one
    # continuously playable file without needing an audio-editing library.
    output_path.write_bytes(b"".join(audio_parts))
    return True


def _generate_via_bark(text: str, output_path: Path) -> bool:
    global _tts_pipeline

    try:
        import numpy as np
        import torch
        from scipy.io.wavfile import write as write_wav
        from transformers import pipeline

        if _tts_pipeline is None:
            device = 0 if torch.cuda.is_available() else -1
            # In air-gapped mode, force local-files-only so this fails fast
            # (raises immediately) instead of retrying HTTP calls to the
            # HuggingFace Hub for a model that was never downloaded.
            local_only = NETWORK_MODE == "air-gapped"
            _tts_pipeline = pipeline(
                "text-to-speech",
                model="suno/bark-small",
                device=device,
                model_kwargs={"local_files_only": local_only} if local_only else {},
            )

        chunks = _split_into_chunks(text, _BARK_MAX_CHARS)
        if not chunks:
            return False

        sampling_rate = None
        audio_segments = []
        for chunk in chunks:
            speech = _tts_pipeline(chunk)
            sampling_rate = speech["sampling_rate"]
            audio_data = speech["audio"]
            if audio_data.dtype != "float32":
                audio_data = audio_data.astype("float32")
            audio_segments.append(audio_data.reshape(-1))

        combined = np.concatenate(audio_segments) if len(audio_segments) > 1 else audio_segments[0]
        write_wav(output_path, sampling_rate, combined)
        return True
    except Exception as exc:
        logger.warning("Bark TTS failed: %s", exc)
        return False


def _write_narration_script(text: str, output_path: Path, note: str = "") -> Path:
    script_path = output_path.with_suffix(".txt")
    script_path.write_text(
        f"# Narration Script\n\n{note}\n\n{text}\n",
        encoding="utf-8",
    )
    return script_path


def generate_audio_from_text(
    text: str,
    output_filename: str,
    output_dir: Optional[Path] = None,
) -> Path:
    """Generate narration audio (or a script fallback) from text.

    The full text is synthesized (in chunks per-backend, then
    concatenated) rather than being truncated to a single call's character
    limit, so narration for large decks actually covers the whole deck.
    """
    if not text or not text.strip():
        text = "No narration text was provided for this slide."

    base_dir = output_dir or Path("./data/generated_audio")
    base_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(output_filename).stem
    output_path = base_dir / f"{stem}.mp3"

    settings = get_settings()

    if settings.llm_provider == "kaggle" or NETWORK_MODE == "remote":
        if _generate_via_kaggle(text, output_path):
            return output_path

    if _generate_via_gtts(text, output_path):
        return output_path

    wav_path = base_dir / f"{stem}.wav"
    if _generate_via_bark(text, wav_path):
        return wav_path

    return _write_narration_script(
        text,
        output_path,
        note="Audio generation unavailable — use this script for manual narration or Kaggle TTS.",
    )
