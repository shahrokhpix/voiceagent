import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

import imageio_ffmpeg
import requests

logger = logging.getLogger("voiceagent")

DEFAULT_TTS_MODELS = [
    "gpt-4o-mini-tts",
    "tts-1",
    "gemini-2.5-flash-preview-tts",
    "gemini-2.5-pro-preview-tts",
]

DEFAULT_STT_MODELS = [
    "gapgpt/whisper-1",
    "whisper-1",
]

OPENAI_VOICES = {
    "male": ("echo", "onyx", "fable"),
    "female": ("nova", "shimmer", "coral"),
}

GEMINI_VOICES = {
    "male": ("Puck", "Charon"),
    "female": ("Kore", "Aoede"),
}


class RateLimitError(Exception):
    pass


class TTSFailedError(Exception):
    pass


class GapGPTClient:
    MAX_RETRIES = 2

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.gapgpt.app/v1",
        stt_model: str = "gapgpt/whisper-1",
        stt_models: list[str] | None = None,
        chat_model: str = "gapgpt-qwen-3.6",
        chat_temperature: float = 0.8,
        tts_models: list[str] | None = None,
        tts_speed: float = 1.25,
        tts_atempo: float = 1.05,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.stt_model = stt_model
        self.stt_models = stt_models or [stt_model]
        self.chat_model = chat_model
        self.chat_temperature = chat_temperature
        self.tts_models = tts_models or DEFAULT_TTS_MODELS.copy()
        self.tts_speed = tts_speed
        self.tts_atempo = tts_atempo
        self._ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    @classmethod
    def from_env(cls, api_key: str, base_url: str) -> "GapGPTClient":
        models_env = os.getenv("GAPGPT_TTS_MODELS", "")
        tts_models = [m.strip() for m in models_env.split(",") if m.strip()]
        if not tts_models:
            primary = os.getenv("GAPGPT_TTS_MODEL", "gpt-4o-mini-tts")
            tts_models = [primary] + [m for m in DEFAULT_TTS_MODELS if m != primary]

        stt_env = os.getenv("GAPGPT_STT_MODELS", "")
        stt_models = [m.strip() for m in stt_env.split(",") if m.strip()]
        primary_stt = os.getenv("GAPGPT_STT_MODEL", "gapgpt/whisper-1")
        if not stt_models:
            stt_models = [primary_stt] + [m for m in DEFAULT_STT_MODELS if m != primary_stt]

        return cls(
            api_key=api_key,
            base_url=base_url,
            stt_model=primary_stt,
            stt_models=stt_models,
            chat_model=os.getenv("GAPGPT_CHAT_MODEL", "gapgpt-qwen-3.6"),
            chat_temperature=float(os.getenv("GAPGPT_CHAT_TEMPERATURE", "0.8")),
            tts_models=tts_models,
            tts_speed=float(os.getenv("GAPGPT_TTS_SPEED", "1.25")),
            tts_atempo=float(os.getenv("GAPGPT_TTS_ATEMPO", "1.05")),
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _retry_wait(self, attempt: int, response: requests.Response | None) -> float:
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after and retry_after.replace(".", "", 1).isdigit():
                return float(retry_after)
        return min(2 ** attempt, 6)

    def _post_with_retry(
        self,
        url: str,
        *,
        json_payload: dict | None = None,
        files: dict | None = None,
        data: dict | None = None,
    ) -> requests.Response:
        last_response: requests.Response | None = None
        for attempt in range(self.MAX_RETRIES):
            response = requests.post(
                url,
                headers=self._headers(),
                json=json_payload,
                files=files,
                data=data,
                timeout=120,
            )
            if response.status_code != 429:
                return response

            last_response = response
            wait = self._retry_wait(attempt, response)
            logger.warning("Rate limited on %s, retry %s/%s in %.1fs", url, attempt + 1, self.MAX_RETRIES, wait)
            time.sleep(wait)

        return last_response if last_response is not None else response

    def transcribe(self, audio_path: Path, language: str | None = None) -> str:
        stt_language = language
        if stt_language is None:
            env_lang = os.getenv("GAPGPT_STT_LANGUAGE", "").strip()
            stt_language = env_lang or None

        errors: list[str] = []
        audio_bytes = audio_path.read_bytes()

        for model in self.stt_models:
            data: dict[str, str] = {"model": model}
            if stt_language:
                data["language"] = stt_language

            response = self._post_with_retry(
                f"{self.base_url}/audio/transcriptions",
                files={"file": (audio_path.name, audio_bytes)},
                data=data,
            )
            if response.status_code == 429:
                errors.append(f"{model}: rate limited")
                logger.warning("STT 429: model=%s", model)
                continue

            if response.status_code == 200:
                text = response.json().get("text", "").strip()
                if text:
                    logger.info("STT ok: model=%s (Whisper)", model)
                    return text
                errors.append(f"{model}: empty transcript")
                continue

            detail = response.text[:120]
            errors.append(f"{model}: HTTP {response.status_code} {detail}")
            logger.warning("STT failed: model=%s status=%s", model, response.status_code)

        if errors:
            logger.error("All Whisper STT models failed: %s", " | ".join(errors))
        raise RateLimitError("تبدیل ویس به متن ناموفق بود")

    def chat(self, messages: list[dict]) -> str:
        response = self._post_with_retry(
            f"{self.base_url}/chat/completions",
            json_payload={
                "model": self.chat_model,
                "messages": messages,
                "max_tokens": int(os.getenv("GAPGPT_MAX_TOKENS", "800")),
                "temperature": self.chat_temperature,
            },
        )
        if response.status_code == 429:
            raise RateLimitError()
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        content = message.get("content")
        if content:
            return content.strip()
        reasoning = message.get("reasoning") or message.get("reasoning_content")
        if reasoning:
            return reasoning.strip()
        return ""

    def chat_structured(self, messages: list[dict]) -> str:
        payload = {
            "model": self.chat_model,
            "messages": messages,
            "max_tokens": int(os.getenv("GAPGPT_MAX_TOKENS", "1000")),
            "temperature": self.chat_temperature,
            "response_format": {"type": "json_object"},
        }
        response = self._post_with_retry(
            f"{self.base_url}/chat/completions",
            json_payload=payload,
        )
        if response.status_code == 429:
            raise RateLimitError()
        if response.status_code >= 400:
            logger.warning("Structured chat failed (%s), falling back", response.status_code)
            return self.chat(messages)
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        content = message.get("content")
        if content:
            return content.strip()
        return self.chat(messages)

    def _is_gemini_tts(self, model: str) -> bool:
        return model.startswith("gemini")

    def _voices_for_model(self, model: str, gender: str) -> list[str]:
        if self._is_gemini_tts(model):
            return list(GEMINI_VOICES.get(gender, GEMINI_VOICES["female"]))
        return list(OPENAI_VOICES.get(gender, OPENAI_VOICES["female"]))

    def _build_tts_payload(
        self,
        model: str,
        text: str,
        voice: str,
        instructions: str,
        speed: float,
    ) -> dict:
        if self._is_gemini_tts(model):
            return {"model": model, "input": text, "voice": voice}

        payload: dict = {
            "model": model,
            "voice": voice,
            "input": text,
        }
        if model == "gpt-4o-mini-tts":
            payload["instructions"] = instructions
            payload["speed"] = speed
        elif model == "tts-1":
            payload["speed"] = speed
        return payload

    def _try_tts_request(self, payload: dict) -> requests.Response:
        return requests.post(
            f"{self.base_url}/audio/speech",
            headers={**self._headers(), "Content-Type": "application/json"},
            json=payload,
            timeout=120,
        )

    def text_to_speech(
        self,
        text: str,
        voice: str,
        instructions: str,
        speed: float | None = None,
        gender: str = "female",
        tone: str = "casual",
        language: str = "fa",
    ) -> Path:
        if os.getenv("SKIP_GAPGPT_TTS", "").lower() in ("1", "true", "yes"):
            logger.info("Skipping GapGPT TTS (SKIP_GAPGPT_TTS)")
            return self._fallback_tts(text, gender=gender, tone=tone, language=language)

        speech_speed = speed if speed is not None else self.tts_speed
        errors: list[str] = []
        rate_limited_models = 0

        for model in self.tts_models:
            voices = self._voices_for_model(model, gender)
            if voice in voices:
                voices = [voice] + [v for v in voices if v != voice]
            else:
                voices = voices[:1]

            model_rate_limited = False
            for model_voice in voices:
                payload = self._build_tts_payload(
                    model, text, model_voice, instructions, speech_speed
                )
                response = self._try_tts_request(payload)
                if response.status_code == 200 and response.content:
                    logger.info("TTS ok: model=%s voice=%s", model, model_voice)
                    mp3_path = Path(tempfile.mktemp(suffix=".mp3"))
                    mp3_path.write_bytes(response.content)
                    return mp3_path

                if response.status_code == 429:
                    logger.warning("TTS 429: model=%s", model)
                    model_rate_limited = True
                    break

                detail = response.text[:120]
                errors.append(f"{model}/{model_voice}: HTTP {response.status_code} {detail}")
                logger.warning(
                    "TTS failed: model=%s voice=%s status=%s",
                    model,
                    model_voice,
                    response.status_code,
                )
                break

            if model_rate_limited:
                rate_limited_models += 1
                if rate_limited_models >= 1:
                    logger.warning("GapGPT TTS rate limited, trying fallback TTS")
                    return self._fallback_tts(text, gender=gender, tone=tone, language=language)

        logger.error("All GapGPT TTS models failed: %s", " | ".join(errors[-6:]))
        return self._fallback_tts(text, gender=gender, tone=tone, language=language)

    def _elevenlabs_fallback(
        self,
        text: str,
        gender: str = "female",
    ) -> Path:
        from elevenlabs_client import text_to_mp3

        api_key = os.getenv("ELEVENLABS_API_KEY", "")
        if not api_key:
            raise TTSFailedError("ElevenLabs API key not set")

        logger.info("Trying ElevenLabs TTS (gender=%s)", gender)
        return text_to_mp3(text, api_key=api_key, gender=gender)

    def _fallback_tts(
        self,
        text: str,
        gender: str = "female",
        tone: str = "casual",
        language: str = "fa",
    ) -> Path:
        skip_eleven = os.getenv("SKIP_ELEVENLABS", "").lower() in ("1", "true", "yes")
        if os.getenv("ELEVENLABS_API_KEY") and not skip_eleven:
            try:
                return self._elevenlabs_fallback(text, gender=gender)
            except Exception as exc:
                logger.warning("ElevenLabs failed: %s", exc)

        return self._edge_tts_fallback(text, gender=gender, tone=tone, language=language)

    def _edge_tts_fallback(
        self,
        text: str,
        gender: str = "female",
        tone: str = "casual",
        language: str = "fa",
    ) -> Path:
        from edge_tts_client import text_to_mp3

        logger.info("Falling back to Edge TTS (lang=%s, gender=%s, tone=%s)", language, gender, tone)
        try:
            return text_to_mp3(text, gender=gender, tone=tone, language=language)
        except Exception as exc:
            logger.exception("Edge TTS failed")
            raise TTSFailedError("همه مدل‌های TTS ناموفق بودند") from exc

    def text_to_voice_ogg(
        self,
        text: str,
        voice: str,
        instructions: str,
        speed: float | None = None,
        gender: str = "female",
        tone: str = "casual",
        language: str = "fa",
    ) -> Path:
        mp3_path = self.text_to_speech(
            text,
            voice=voice,
            instructions=instructions,
            speed=speed,
            gender=gender,
            tone=tone,
            language=language,
        )
        ogg_path = Path(tempfile.mktemp(suffix=".ogg"))
        ffmpeg_cmd = [
            self._ffmpeg,
            "-y",
            "-i",
            str(mp3_path),
        ]
        if self.tts_atempo > 1.0:
            ffmpeg_cmd.extend(["-filter:a", f"atempo={self.tts_atempo}"])
        ffmpeg_cmd.extend(
            [
                "-c:a",
                "libopus",
                "-b:a",
                "64k",
                "-application",
                "voip",
                "-ar",
                "48000",
                str(ogg_path),
            ]
        )
        try:
            subprocess.run(
                ffmpeg_cmd,
                check=True,
                capture_output=True,
            )
            return ogg_path
        finally:
            mp3_path.unlink(missing_ok=True)
