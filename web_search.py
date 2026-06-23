import logging
import re

logger = logging.getLogger("voiceagent")

SEARCH_KEYWORDS = (
    "امروز",
    "الان",
    "اخبار",
    "خبر",
    "قیمت",
    "نرخ",
    "آب و هوا",
    "هوا",
    "کیست",
    "چیه",
    "چنده",
    "چند است",
    "کجاست",
    "آخرین",
    "جدید",
    "سرچ",
    "جستجو",
    "بگرد",
    "پیدا کن",
    "نتایج",
    "مسابقه",
    "نتیجه",
    "دلار",
    "تورم",
    "انتخابات",
)

SKIP_SEARCH_KEYWORDS = (
    "سلام",
    "خوبی",
    "چطوری",
    "حالم",
    "فال",
    "ممنون",
    "مرسی",
    "خداحافظ",
    "شبت بخیر",
)

SKIP_SEARCH_PATTERNS = (
    "پاسخ نمید",
    "پاسخ نمی",
    "جواب نمید",
    "جواب نمی",
    "کار نمیکن",
    "کار نمی‌کن",
    "ربات",
    "ویس نمید",
    "ویس نمی",
)


def needs_search(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    if len(normalized) < 8:
        return False
    if any(pattern in normalized for pattern in SKIP_SEARCH_PATTERNS):
        return False
    if any(k in normalized for k in SKIP_SEARCH_KEYWORDS) and len(normalized) < 30:
        if "?" not in normalized and "؟" not in normalized:
            return False
    if "?" in text or "؟" in text:
        return any(k in normalized for k in SEARCH_KEYWORDS)
    return any(k in normalized for k in SEARCH_KEYWORDS)


def search_web(query: str, max_results: int = 5) -> str:
    results = search_web_results(query, max_results=max_results)
    if not results:
        return ""
    return "\n".join(
        f"- {item['title']}: {item['body']}"
        for item in results
        if item.get("title") or item.get("body")
    )


def search_web_results(query: str, max_results: int = 5) -> list[dict]:
    try:
        from ddgs import DDGS

        results: list[dict] = []
        with DDGS() as ddgs:
            for item in ddgs.text(query, max_results=max_results):
                title = item.get("title", "")
                body = item.get("body", "")
                href = item.get("href", "")
                if title or body or href:
                    results.append({"title": title, "body": body, "href": href})

        if not results:
            logger.warning("Web search returned no results for: %s", query[:80])
            return []
        logger.info("Web search found %d results for: %s", len(results), query[:80])
        return results
    except Exception:
        logger.exception("Web search failed for query: %s", query)
        return []
