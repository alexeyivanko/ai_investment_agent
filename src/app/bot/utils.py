import re

TELEGRAM_LIMIT = 4096
_SAFE_LIMIT = 3900  # запас под HTML-сущности

_TAG_RE = re.compile(r"</?(?:b|i|u|s|code|pre|a|em|strong)(?:\s[^>]*)?>", re.IGNORECASE)


def split_message(text: str, limit: int = _SAFE_LIMIT) -> list[str]:
    """Делит длинный текст на части по границам строк (при необходимости жёстко)."""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        # слишком длинную строку режем жёстко
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def strip_html(text: str) -> str:
    """Превращает HTML-ответ в простой текст (запасной вариант при ошибке разметки)."""
    plain = _TAG_RE.sub("", text)
    return plain.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
