"""Eşleştirme için Türkçe duyarlı metin normalleştirme."""
import re
import unicodedata

_MARKER = re.compile(r"\[(?:Satır|Paragraf|Sayfa)[^\]]*\]\s*")


def fold(text: str) -> str:
    """Küçük harf, aksansız, tek boşluklu biçim. İ/I/ı tuzaklarına karşı güvenli."""
    text = text.replace("İ", "i").replace("I", "ı")
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("ı", "i")
    return re.sub(r"\s+", " ", text).strip()


def strip_markers(text: str) -> str:
    """İndeksin eklediği [Satır 3] gibi konum işaretlerini kaldırır."""
    return _MARKER.sub("", text)


def words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))
