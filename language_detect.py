import re
from dataclasses import dataclass

KURDISH_CHARS = set("ڕەێۆئ")
KURDISH_SORANI_WORDS = (
    "سڵاو",
    "چۆنی",
    "سوپاس",
    "باشە",
    "ناوباش",
    "کوردی",
    "ئەمڕۆ",
    "چی",
    "کەی",
)
KURDISH_KURMANJI_LATIN = re.compile(
    r"\b(slaw|spas|baş|baş e|çawa|rojbaş|roj baş|kurdî|kurmancî)\b",
    re.IGNORECASE,
)

MAZANDARANI_WORDS = (
    "وره",
    "وَرِه",
    "دله",
    "دله‌",
    "چته",
    "چِتِه",
    "خشه",
    "خَشِه",
    "دمه",
    "دَما",
    "هچا",
    "کجا",
    "بخیر",
    "مازنی",
    "مازندرون",
    "تبرستون",
)

TURKISH_CHARS = re.compile(r"[ğüşöçıİĞÜŞÖÇ]")
TURKISH_WORDS = (
    "merhaba",
    "nasılsın",
    "nasıl",
    "teşekkür",
    "günaydın",
    "iyi",
    "değil",
    "evet",
    "hayır",
    "lütfen",
    "tamam",
)

AZERI_WORDS = (
    "salam",
    "necəsən",
    "necesen",
    "sağ ol",
    "sag ol",
    "yaxşı",
    "yaxshi",
    "azərbaycan",
    "azerbaycan",
)

ENGLISH_WORDS = (
    "the",
    "is",
    "are",
    "how",
    "what",
    "hello",
    "thanks",
    "please",
    "you",
    "your",
    "why",
    "when",
    "where",
)

ARABIC_WORDS = (
    "السلام",
    "كيف",
    "شكرا",
    "شكراً",
    "نعم",
    "لا",
    "مرحبا",
    "اليوم",
)


@dataclass(frozen=True)
class SpeechProfile:
    language: str
    dialect: str | None
    label_fa: str
    tts_language: str

    @property
    def uses_persian_tts(self) -> bool:
        return self.tts_language in ("fa", "ku", "mzn")


def _latin_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    latin = sum(1 for c in letters if ord(c) < 128)
    return latin / len(letters)


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(word in lowered or word in text for word in words)


def _count_word_hits(text: str, words: tuple[str, ...]) -> int:
    lowered = text.lower()
    return sum(1 for word in words if word in lowered or word in text)


def detect_speech_profile(text: str) -> SpeechProfile:
    sample = text.strip()
    if not sample:
        return SpeechProfile("fa", None, "فارسی معیار", "fa")

    if _contains_any(sample, MAZANDARANI_WORDS):
        return SpeechProfile("mzn", "mazandarani", "مازندرانی", "fa")

    if any(ch in sample for ch in KURDISH_CHARS) or _contains_any(
        sample, KURDISH_SORANI_WORDS
    ):
        return SpeechProfile("ku", "sorani", "کُردی سورانی", "fa")

    if KURDISH_KURMANJI_LATIN.search(sample):
        return SpeechProfile("ku", "kurmanji", "کُردی کرمانجی", "fa")

    latin_ratio = _latin_ratio(sample)
    if latin_ratio > 0.45:
        tr_score = _count_word_hits(sample, TURKISH_WORDS) + (
            2 if TURKISH_CHARS.search(sample) else 0
        )
        az_score = _count_word_hits(sample, AZERI_WORDS)
        en_score = _count_word_hits(sample, ENGLISH_WORDS)

        if tr_score >= max(en_score, az_score) and tr_score > 0:
            return SpeechProfile("tr", None, "ترکی", "tr")
        if az_score > en_score and az_score > 0:
            return SpeechProfile("az", None, "آذری", "tr")
        if en_score > 0 or latin_ratio > 0.7:
            return SpeechProfile("en", None, "انگلیسی", "en")

    if _contains_any(sample, ARABIC_WORDS) and not _contains_any(
        sample, ("است", "هست", "می", "که", "چی", "چطور")
    ):
        return SpeechProfile("ar", None, "عربی", "ar")

    if TURKISH_CHARS.search(sample) or _contains_any(sample, TURKISH_WORDS):
        return SpeechProfile("tr", None, "ترکی", "tr")

    return SpeechProfile("fa", None, "فارسی معیار", "fa")


def build_adaptation_hint(profile: SpeechProfile) -> str:
    hints = {
        "fa": (
            "کاربر فارسی معیار صحبت کرده. با فارسی ایرانی بسیار دقیق، روان و تمیز پاسخ بده. "
            "لهجه تهرانی یا محاوره‌ای استاندارد ایران را حفظ کن."
        ),
        "mzn": (
            "کاربر با لهجه مازندرانی حرف زده. با همان لهجه مازندرانی محاوره‌ای و طبیعی جواب بده. "
            "مضمون را دقیق و کامل بگو."
        ),
        "ku": (
            "کاربر کُردی حرف زده. به همان زبان کُردی (سورانی یا کرمانجی مطابق پیام کاربر) "
            "و با لهجه طبیعی پاسخ بده."
        ),
        "tr": (
            "Kullanıcı Türkçe konuştu. Doğal ve akıcı İstanbul Türkçesiyle, kullanıcının tonuna "
            "uygun cevap ver."
        ),
        "az": (
            "کاربر آذری صحبت کرده. به ترکی آذری طبیعی و محاوره‌ای پاسخ بده."
        ),
        "en": (
            "The user spoke English. Reply in natural, fluent English and match their tone "
            "(casual or formal)."
        ),
        "ar": (
            "المستخدم يتحدث بالعربية. رد بالعربية المناسبة لأسلوبه، بوضوح ودقة."
        ),
    }
    return hints.get(profile.language, hints["fa"])
