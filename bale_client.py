from pathlib import Path

import requests


class BaleClient:
    def __init__(self, token: str):
        self.token = token
        self.api_base = f"https://tapi.bale.ai/bot{token}"
        self.file_base = f"https://tapi.bale.ai/file/bot{token}"

    def _request(self, method: str, **params):
        payload = {
            key: str(value) if key == "chat_id" else value
            for key, value in params.items()
        }
        response = requests.post(f"{self.api_base}/{method}", json=payload, timeout=60)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(f"Bale API error on {method}: {data}")
        return data["result"]

    def get_updates(
        self,
        offset: int | None = None,
        timeout: int = 30,
        limit: int = 50,
    ) -> list[dict]:
        params: dict = {"timeout": timeout, "limit": limit}
        if offset is not None:
            params["offset"] = offset
        return self._request("getUpdates", **params)

    def delete_webhook(self) -> None:
        self._request("deleteWebhook")

    def send_chat_action(self, chat_id: int, action: str) -> None:
        self._request("sendChatAction", chat_id=chat_id, action=action)

    def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict | None = None,
    ) -> dict:
        params: dict = {"chat_id": chat_id, "text": text}
        if reply_markup:
            params["reply_markup"] = reply_markup
        return self._request("sendMessage", **params)

    def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        reply_markup: dict | None = None,
    ) -> dict:
        params: dict = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        }
        if reply_markup:
            params["reply_markup"] = reply_markup
        return self._request("editMessageText", **params)

    def edit_message_reply_markup(
        self,
        chat_id: int,
        message_id: int,
        reply_markup: dict | None = None,
    ) -> dict:
        params: dict = {"chat_id": chat_id, "message_id": message_id}
        if reply_markup is not None:
            params["reply_markup"] = reply_markup
        return self._request("editMessageReplyMarkup", **params)

    def send_location(
        self,
        chat_id: int,
        latitude: float,
        longitude: float,
        title: str = "",
    ) -> dict:
        params: dict = {
            "chat_id": chat_id,
            "latitude": latitude,
            "longitude": longitude,
        }
        if title:
            params["title"] = title
        return self._request("sendLocation", **params)

    def answer_callback_query(
        self,
        callback_query_id: str,
        text: str | None = None,
    ) -> None:
        params: dict = {"callback_query_id": callback_query_id}
        if text:
            params["text"] = text
        self._request("answerCallbackQuery", **params)

    def download_file(self, file_id: str, destination: Path) -> Path:
        file_info = self._request("getFile", file_id=file_id)
        file_path = file_info["file_path"]
        response = requests.get(f"{self.file_base}/{file_path}", timeout=120)
        response.raise_for_status()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(response.content)
        return destination

    def send_voice(self, chat_id: int, voice_path: Path) -> None:
        with voice_path.open("rb") as voice_file:
            response = requests.post(
                f"{self.api_base}/sendVoice",
                data={"chat_id": str(chat_id)},
                files={"voice": (voice_path.name, voice_file, "audio/ogg")},
                timeout=120,
            )
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(f"Bale sendVoice error: {data}")

    def send_audio(self, chat_id: int, audio_path: Path) -> None:
        mime = "audio/mpeg" if audio_path.suffix.lower() == ".mp3" else "audio/ogg"
        with audio_path.open("rb") as audio_file:
            response = requests.post(
                f"{self.api_base}/sendAudio",
                data={"chat_id": str(chat_id)},
                files={"audio": (audio_path.name, audio_file, mime)},
                timeout=120,
            )
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(f"Bale sendAudio error: {data}")
