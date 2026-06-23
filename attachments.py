import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import requests

logger = logging.getLogger("voiceagent")

USER_AGENT = "VoiceAgentBaleBot/1.0"


@dataclass
class Attachment:
    type: str
    title: str = ""
    body: str = ""
    url: str = ""
    latitude: float | None = None
    longitude: float | None = None

    def is_valid(self) -> bool:
        if self.type == "link":
            return bool(self.url.startswith("http"))
        if self.type == "text":
            return bool((self.title or self.body).strip())
        if self.type == "location":
            return self.latitude is not None and self.longitude is not None
        return False


RICH_CONTENT_KEYWORDS = (
    "لینک",
    "لینکش",
    "لینک رو",
    "مقاله",
    "خبر",
    "خلاصه",
    "نتیجه جستجو",
    "نتایج",
    "سایت",
    "منبع",
    "بفرست",
    "بفرستش",
    "بفرستید",
    "لوکیشن",
    "موقعیت",
    "نقشه",
    "آدرس",
    "کجاست",
    "location",
    "link",
    "article",
    "news",
)


def should_include_search_attachments(text: str) -> bool:
    return needs_rich_content(text)


def needs_rich_content(text: str) -> bool:
    lowered = text.lower()
    if any(keyword in lowered for keyword in RICH_CONTENT_KEYWORDS):
        return True
    from web_search import needs_search

    return needs_search(text)


def geocode_place(query: str) -> tuple[float, float] | None:
    place = query.strip()
    if not place:
        return None
    try:
        response = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": place, "format": "json", "limit": 1},
            headers={"User-Agent": USER_AGENT},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        if not data:
            return None
        return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception:
        logger.exception("Geocode failed for: %s", place[:80])
        return None


def _clean_url(url: str) -> str:
    url = url.strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https"):
        return url
    return ""


def parse_attachments_payload(raw: Any) -> list[Attachment]:
    if not isinstance(raw, list):
        return []

    attachments: list[Attachment] = []
    for item in raw[:5]:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type", "")).strip().lower()
        title = str(item.get("title", "")).strip()
        body = str(item.get("body", "")).strip()
        url = _clean_url(str(item.get("url", "")))

        if kind == "link" and url:
            attachments.append(Attachment(type="link", title=title or url, url=url, body=body))
            continue

        if kind == "text" and (title or body):
            attachments.append(Attachment(type="text", title=title or "پیوست", body=body))
            continue

        if kind == "location":
            lat = item.get("latitude")
            lon = item.get("longitude")
            if lat is not None and lon is not None:
                attachments.append(
                    Attachment(
                        type="location",
                        title=title or "موقعیت",
                        latitude=float(lat),
                        longitude=float(lon),
                    )
                )
                continue
            place = str(item.get("place", "")).strip() or title
            coords = geocode_place(place)
            if coords:
                attachments.append(
                    Attachment(
                        type="location",
                        title=title or place,
                        latitude=coords[0],
                        longitude=coords[1],
                    )
                )
    return [item for item in attachments if item.is_valid()]


def attachments_from_search(results: list[dict]) -> list[Attachment]:
    if not results:
        return []

    items: list[Attachment] = []
    summary_lines = [
        f"• {r.get('title', '')}: {r.get('body', '')[:140]}"
        for r in results[:3]
        if r.get("title") or r.get("body")
    ]
    if summary_lines:
        items.append(
            Attachment(
                type="text",
                title="خلاصه نتایج جستجو",
                body="\n".join(summary_lines),
            )
        )

    for result in results[:4]:
        url = _clean_url(result.get("href", ""))
        title = result.get("title", "").strip()
        body = result.get("body", "").strip()
        if not url:
            continue
        items.append(Attachment(type="link", title=title or url, url=url, body=body))
    return items


def merge_attachments(*groups: list[Attachment]) -> list[Attachment]:
    merged: list[Attachment] = []
    seen_urls: set[str] = set()
    for group in groups:
        for item in group:
            if item.type == "link":
                if item.url in seen_urls:
                    continue
                seen_urls.add(item.url)
            merged.append(item)
            if len(merged) >= 5:
                return merged
    return merged


def deliver_attachments(bale, chat_id: int, attachments: list[Attachment]) -> None:
    if not attachments:
        return

    for item in attachments:
        try:
            if item.type == "link":
                text = f"🔗 {item.title}\n{item.url}"
                if item.body:
                    text += f"\n\n{item.body[:500]}"
                bale.send_message(chat_id, text)
            elif item.type == "text":
                title = item.title or "پیوست"
                body = item.body.strip()
                bale.send_message(chat_id, f"📄 {title}\n━━━━━━━━━━━━━━━━\n{body[:3500]}")
            elif item.type == "location":
                bale.send_location(
                    chat_id,
                    latitude=item.latitude,
                    longitude=item.longitude,
                    title=item.title or "موقعیت",
                )
        except Exception:
            logger.exception(
                "Failed to deliver attachment type=%s to chat %s",
                item.type,
                chat_id,
            )
