import re

from num2words import num2words

ARABIC_TO_PERSIAN = str.maketrans(
    {
        "ي": "ی",
        "ك": "ک",
        "ة": "ه",
        "ؤ": "و",
        "إ": "ا",
        "أ": "ا",
        "ٱ": "ا",
        "ۀ": "ه",
    }
)

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

SPEECH_REPLACEMENTS = (
    (r"\bUSD\b", "دلار"),
    (r"\bEUR\b", "یورو"),
    (r"\bTOMAN\b", "تومان"),
    (r"%", " درصد "),
    (r"\$", " دلار "),
    (r"€", " یورو "),
    (r"«", ""),
    (r"»", ""),
    (r"…", "، "),
)


def normalize_persian(text: str) -> str:
    text = text.translate(ARABIC_TO_PERSIAN)
    text = text.replace("\u200c", " ")
    text = re.sub(r"[A-Za-z]{2,}", "", text)
    for pattern, replacement in SPEECH_REPLACEMENTS:
        text = re.sub(pattern, replacement, text)
    return text


def _digits_to_words(match: re.Match) -> str:
    raw = match.group(0).translate(PERSIAN_DIGITS).replace(",", "").replace("،", "")
    if not raw.isdigit():
        return match.group(0)
    value = int(raw)
    if value > 999_999_999:
        return match.group(0)
    try:
        return num2words(value, lang="fa")
    except (NotImplementedError, ValueError):
        return match.group(0)


def numbers_to_words(text: str) -> str:
    text = text.translate(PERSIAN_DIGITS)
    return re.sub(r"\d[\d,،]*", _digits_to_words, text)


def prepare_for_persian_tts(text: str) -> str:
    text = normalize_persian(text)
    text = numbers_to_words(text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()
