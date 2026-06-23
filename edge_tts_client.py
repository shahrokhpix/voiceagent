import asyncio
import logging
import tempfile
from pathlib import Path

import edge_tts

logger = logging.getLogger("voiceagent")

EDGE_VOICES = {
    "male": "fa-IR-FaridNeural",
    "female": "fa-IR-DilaraNeural",
}

TONE_RATE = {
    "casual": "+12%",
    "formal": "+5%",
    "funny": "+18%",
    "calm": "+0%",
}


def text_to_mp3(
    text: str,
    gender: str = "female",
    tone: str = "casual",
    language: str = "fa",
) -> Path:
    voice = EDGE_VOICES.get(gender, EDGE_VOICES["female"])
    rate = TONE_RATE.get(tone, "+10%")
    mp3_path = Path(tempfile.mktemp(suffix=".mp3"))

    async def _synthesize() -> None:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(str(mp3_path))

    asyncio.run(_synthesize())
    logger.info("Edge TTS ok: voice=%s rate=%s", voice, rate)
    return mp3_path
