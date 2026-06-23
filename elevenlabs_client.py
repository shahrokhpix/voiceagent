import logging
import os
import tempfile
from pathlib import Path

import requests

logger = logging.getLogger("voiceagent")

ELEVENLABS_VOICES = {
    "female": "21m00Tcm4TlvDq8ikWAM",  # Rachel
    "male": "JBFqnCBsd6RMkjVDRZzb",    # George
}

DEFAULT_MODEL = "eleven_multilingual_v2"


def text_to_mp3(
    text: str,
    api_key: str,
    gender: str = "female",
    model_id: str | None = None,
) -> Path:
    voice_id = ELEVENLABS_VOICES.get(gender, ELEVENLABS_VOICES["female"])
    mp3_path = Path(tempfile.mktemp(suffix=".mp3"))

    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        json={
            "text": text,
            "model_id": model_id or os.getenv("ELEVENLABS_MODEL", DEFAULT_MODEL),
        },
        timeout=120,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"ElevenLabs HTTP {response.status_code}: {response.text[:200]}"
        )

    mp3_path.write_bytes(response.content)
    logger.info("ElevenLabs TTS ok: voice=%s model=%s", voice_id, model_id or DEFAULT_MODEL)
    return mp3_path
