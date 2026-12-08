"""Turn files from context/ into (title, sections). A section is (page number or None, text).

PDF   -> one section per page (citations keep page numbers)
HTML  -> one section; navigation, scripts, styles, headers and footers are dropped
MD/TXT-> one section; auto-generated blocks (crawler inventory, textbook status) are dropped,
         because file lists and checksums are bookkeeping, not knowledge
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

Section = tuple[int | None, str]

# Blocks our own tools write into markdown files; strip them before indexing.
GENERATED_BLOCK = re.compile(r"<!-- BEGIN (?:AUTO-INVENTORY|TEXTBOOK STATUS).*?<!-- END (?:AUTO-INVENTORY|TEXTBOOK STATUS) -->",
                             re.S)


def clean(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub("[\u200b\u200c\u200d\u2060\ufeff]", "", text)          # zero-width characters
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)            # re-join hyphenated line breaks
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)             # single newlines -> spaces
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _generic_title(title: str) -> bool:
    t = title.strip().lower()
    return (len(t) < 4 or t in ("document", "title", "untitled")
            or t.startswith(("microsoft word", "untitled"))
            or bool(re.search(r"\.(docx?|pdf|tex|indd)\b", t))
            or bool(re.search(r"\b(final|draft|copy|v\d+)\b", t)))       # "Masters Thesis Final"


def extract_pdf(path: Path) -> tuple[str, list[Section]]:
    import pymupdf
    with pymupdf.open(path) as doc:
        title = (doc.metadata or {}).get("title") or ""
        pages = [(i + 1, clean(p.get_text("text"))) for i, p in enumerate(doc)]
    return ("" if _generic_title(title) else title.strip()), pages


class _TextFromHTML(HTMLParser):
    """Collect readable text from a web page.

    Dropped: scripts, styles, forms, and page furniture, meaning <nav>/<header>/<footer>/<aside> **and** any
    element whose class or id names it as navigation, a sidebar, header, footer, menu or widget (older themes
    use <div class="nav"> / <div class="sidebar1">). If the page marks its main content with <main> or
    <article>, only that is kept. Element nesting is tracked with a stack so the right closing tag ends a skip.
    """
    SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button",
                 "select", "template"}
    SKIP_CLASS = re.compile(r"(^|[\s_-])(nav|navbar|navigation|sidebar\d*|header|footer|menu|breadcrumbs?|"
                            r"widget|toc-sidebar|skip-link)($|[\s_-])", re.I)
    SKIP_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "menu", "menubar"}
    STRUCTURAL = {"html", "body", "main", "article"}
    MAIN_TAGS = {"main", "article"}
    HEADINGS = {"h1", "h2", "h3"}
    BLOCK = {"p", "div", "section", "article", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "table", "ul", "ol", "dd", "dt", "blockquote", "pre", "figcaption"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.main_parts: list[str] = []
        self.stack: list[tuple[str, bool, bool]] = []   # (tag, starts a skip, starts main content)
        self.skip_depth = 0
        self.main_depth = 0
        self.title = ""
        self._in_title = False
        self.first_heading = ""
        self._in_heading = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in self.VOID:
            if tag == "br":
                self._emit("\n")
            return
        a = dict(attrs)
        marker = " ".join(a.get(k) or "" for k in ("class", "id"))
        skips = (tag in self.SKIP_TAGS
                 or (a.get("role") or "").lower() in self.SKIP_ROLES
                 # Class/id hints never apply to the page structure itself: Docusaurus sites put
                 # class="navigation-with-keyboard" on <body>, which would hide the whole page.
                 or (tag not in self.STRUCTURAL and bool(marker and self.SKIP_CLASS.search(marker))))
        mains = tag in self.MAIN_TAGS
        self.stack.append((tag, skips, mains))
        self.skip_depth += skips
        self.main_depth += mains
        if tag in self.HEADINGS and not self.first_heading and not self.skip_depth:
            self._in_heading = True
        if tag in self.BLOCK:
            self._emit("\n\n" if tag.startswith("h") or tag == "p" else "\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in self.HEADINGS:
            self._in_heading = False
        if tag in self.BLOCK:
            self._emit("\n\n" if tag.startswith("h") or tag == "p" else "\n")
        # Pop back to the matching open tag (tolerates unclosed children); ignore stray closing tags.
        if not any(t == tag for t, _, _ in self.stack):
            return
        while self.stack:
            t, skips, mains = self.stack.pop()
            self.skip_depth -= skips
            self.main_depth -= mains
            if t == tag:
                break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self.skip_depth:
            return
        if self._in_heading:
            self.first_heading += data
        self._emit(data)

    def _emit(self, s: str) -> None:
        if self.skip_depth:
            return
        self.parts.append(s)
        if self.main_depth:
            self.main_parts.append(s)

    def text(self) -> str:
        main = "".join(self.main_parts)
        return main if len(main.strip()) > 200 else "".join(self.parts)


def decode_html(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    if "\ufffd" in text[:5000]:                               # older pages (e.g. NOAA) are Windows-1252
        text = raw.decode("cp1252", errors="replace")
    return text


def html_to_text(html: str) -> tuple[str, str]:
    """(title, readable text) from an HTML string. Used for local files and for web pages."""
    parser = _TextFromHTML()
    parser.feed(html)
    parser.close()
    title = clean(parser.first_heading or parser.title)
    return " ".join(title.split()), clean(parser.text())


def extract_html(path: Path) -> tuple[str, list[Section]]:
    title, text = html_to_text(decode_html(path.read_bytes()))
    return title, [(None, text)]


def extract_text(path: Path) -> tuple[str, list[Section]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    text = GENERATED_BLOCK.sub("", text)
    m = re.search(r"^#\s+(.+)$", text, re.M)
    return (m.group(1).strip() if m else ""), [(None, clean(text))]


EXTRACTORS = {".pdf": extract_pdf, ".html": extract_html, ".htm": extract_html,
              ".md": extract_text, ".txt": extract_text}


def extract(path: Path) -> tuple[str, list[Section]]:
    fn = EXTRACTORS.get(path.suffix.lower())
    if fn is None:
        raise ValueError(f"unsupported file type: {path.suffix}")
    return fn(path)


# --- Titles -----------------------------------------------------------------------------------

def textbook_titles(manifest: Path) -> dict[str, str]:
    """{'gis_textbooks/<file or folder>': 'Book title'} from tools/textbooks.json (empty if missing)."""
    try:
        books = json.loads(manifest.read_text(encoding="utf-8"))["books"]
    except (OSError, ValueError, KeyError):
        return {}
    return {f"gis_textbooks/{b['file']}": b["title"] for b in books if b.get("file")}


def display_title(rel: str, own_title: str, books: dict[str, str]) -> str:
    """Title shown in citations. Textbooks use their manifest title (plus chapter for multi-page books);
    other files use their own title, or the file name."""
    for prefix, book in books.items():
        if rel == prefix:
            return book
        if rel.startswith(prefix + "/"):
            chapter = own_title or Path(rel).stem
            return f"{book}: {chapter}" if chapter and chapter.lower() != book.lower() else book
    return own_title or Path(rel).stem.replace("_", " ")
