"""The text of report PDFs, page by page, for the AI assistant's Report Library tools and the explain pop-up.

`pages(path)` reads every page's text with pypdfium2 (the PDF parser the extraction already uses) and keeps the last few
files in memory, keyed by path, size and modification time, so asking about the same report again doesn't re-read it.
`search(path, query)` ranks the pages by how many of the query's words they hold and returns short snippets.

Only paths the caller resolved itself (a report the Source Library or the Report Library knows) are read; nothing here
takes a path from a browser. The text is other people's writing: callers fence and screen it before a model reads it.
"""
from __future__ import annotations

import re
import threading
from collections import OrderedDict
from pathlib import Path

MAX_FILES = 6           # whole reports kept in memory
MAX_PAGES = 2000        # pages read from one file (a guard against a huge upload)
STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "which", "how", "does", "about",
             "into", "their", "there", "page", "report", "show", "shows", "say", "says", "tell"}

_cache: "OrderedDict[tuple, list[str]]" = OrderedDict()
_lock = threading.Lock()


def pages(path: str | Path) -> list[str]:
    """Each page's text (index 0 is page 1), whitespace tidied. Raises ValueError when the file can't be read as a PDF."""
    path = Path(path)
    stat = path.stat()
    key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(path))
    except Exception as exc:  # noqa: BLE001 (any parse failure: not a readable PDF)
        raise ValueError("That report couldn't be opened as a PDF.") from exc
    try:
        texts = []
        for i in range(min(len(doc), MAX_PAGES)):
            page = doc[i]
            try:
                textpage = page.get_textpage()
                try:
                    texts.append(tidy(textpage.get_text_range()))
                finally:
                    textpage.close()
            finally:
                page.close()
    finally:
        doc.close()
    with _lock:
        _cache[key] = texts
        while len(_cache) > MAX_FILES:
            _cache.popitem(last=False)
    return texts


def tidy(text: str) -> str:
    """Page text with runs of spaces collapsed and blank lines dropped (PDF text comes out ragged)."""
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in (text or "").replace("\r", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


def words(query: str) -> list[str]:
    """The query's meaningful words (lowercase, three letters or more, common words dropped)."""
    return [w for w in re.findall(r"[a-z0-9][a-z0-9%.-]*[a-z0-9%]|[a-z0-9]", (query or "").lower()) if len(w) > 2 and w not in STOPWORDS]


def search(path: str | Path, query: str, limit: int = 5, snippet: int = 220) -> list[tuple[int, str]]:
    """(page number, snippet) for the pages holding most of the query's words, best first."""
    wanted = list(dict.fromkeys(words(query)))
    if not wanted:
        return []
    scored = []
    for number, text in enumerate(pages(path), start=1):
        lowered = text.lower()
        hits = [w for w in wanted if w in lowered]
        if hits:
            scored.append((len(hits), lowered.count(hits[0]), number, text, hits[0]))
    scored.sort(key=lambda s: (-s[0], -s[1], s[2]))
    out = []
    for _hits, _count, number, text, first in scored[:limit]:
        at = text.lower().find(first)
        start = max(0, at - snippet // 3)
        piece = text[start:start + snippet].replace("\n", " ")
        out.append((number, ("…" if start else "") + piece + ("…" if start + snippet < len(text) else "")))
    return out
