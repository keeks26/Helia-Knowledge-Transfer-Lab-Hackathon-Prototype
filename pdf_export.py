"""Dependency-free PDF export for Learning Studio Markdown.

Uses the built-in Helvetica fonts with WinAnsi encoding, so German umlauts, dashes, and
typographic quotes render without embedding fonts. Characters outside Windows-1252 are
replaced. Content flows on A4 pages.
"""
from __future__ import annotations

import re

# Helvetica advance widths (1/1000 em) for characters 32–126, from the standard AFM metrics.
HELVETICA_WIDTHS = (
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278]
    + [556] * 10
    + [278, 278, 584, 584, 584, 556, 1015]
    + [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
    + [278, 278, 278, 469, 556, 333]
    + [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]
    + [334, 260, 334, 584]
)
BOLD_FACTOR = 1.07  # Helvetica-Bold is slightly wider; close enough for line wrapping.
REPLACEMENTS = {"→": "->", "←": "<-", "≥": ">=", "≤": "<=", "✓": "v", "✔": "v", "✗": "x", "\u00a0": " ", "\u202f": " ", "\u2011": "-"}

HEADING = (0.04, 0.42, 0.39)
TEXT = (0.10, 0.12, 0.14)
MUTED = (0.38, 0.41, 0.44)


def text_width(text: str, size: float, bold: bool) -> float:
    units = sum(HELVETICA_WIDTHS[ord(char) - 32] if 32 <= ord(char) <= 126 else 556 for char in text)
    return units * size / 1000 * (BOLD_FACTOR if bold else 1)


def pdf_string(text: str) -> bytes:
    for source, target in REPLACEMENTS.items():
        text = text.replace(source, target)
    raw = text.encode("cp1252", errors="replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def inline_runs(text: str) -> list[tuple[bool, str]]:
    """Split '**bold** text' into (bold, text) runs; other Markdown markers are dropped."""
    runs = []
    for part in re.split(r"(\*\*.+?\*\*)", text.replace("`", "")):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            runs.append((True, part[2:-2]))
        elif part:
            runs.append((False, part))
    return runs


def parse_blocks(markdown: str) -> list[tuple[str, str]]:
    blocks = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if not stripped:
            blocks.append(("gap", ""))
        elif match := re.match(r"^(#{1,4})\s+(.*)$", stripped):
            blocks.append((f"h{len(match.group(1))}", match.group(2)))
        elif match := re.match(r"^[-*•]\s+(.*)$", stripped):
            blocks.append(("bullet", match.group(1)))
        elif re.fullmatch(r"-{3,}|\*{3,}|_{3,}", stripped):
            blocks.append(("hr", ""))
        else:
            blocks.append(("p", stripped))
    return blocks


class Layout:
    def __init__(self, width: float, height: float, margin: float):
        self.width, self.height, self.margin = width, height, margin
        self.pages: list[list[bytes]] = []
        self.new_page()

    def new_page(self) -> None:
        self.ops: list[bytes] = []
        self.pages.append(self.ops)
        self.y = self.height - self.margin

    @property
    def page_is_empty(self) -> bool:
        return not self.ops

    def ensure(self, needed: float) -> None:
        if self.y - needed < self.margin + 18 and not self.page_is_empty:
            self.new_page()

    def rule(self, color: tuple[float, float, float] = MUTED) -> None:
        self.ensure(12)
        self.y -= 6
        self.ops.append(b"%.2f %.2f %.2f RG 0.5 w %.2f %.2f m %.2f %.2f l S" % (*color, self.margin, self.y, self.width - self.margin, self.y))
        self.y -= 8

    def paragraph(self, text: str, size: float, color: tuple[float, float, float], indent: float = 0, bold: bool = False, marker: str = "") -> None:
        """Wrap text into lines, switching between regular and bold fonts per word."""
        leading = size * 1.4
        x = self.margin + indent
        max_width = self.width - self.margin - x
        words = [(bold or run_bold, word) for run_bold, run in inline_runs(text) for word in run.split()]
        lines: list[list[tuple[bool, str]]] = []
        line: list[tuple[bool, str]] = []
        line_width = 0.0
        for word_bold, word in words:
            word_width = text_width(word, size, word_bold)
            space = text_width(" ", size, word_bold) if line else 0
            if line and line_width + space + word_width > max_width:
                lines.append(line)
                line, line_width, space = [], 0.0, 0
            line.append((word_bold, word))
            line_width += space + word_width
        if line:
            lines.append(line)
        for index, words_in_line in enumerate(lines):
            self.ensure(leading)
            self.y -= leading
            if marker and index == 0:
                self.ops.append(b"BT /F1 %.1f Tf %.2f %.2f %.2f rg %.2f %.2f Td %s Tj ET" % (size, *color, x - size * 1.1, self.y, pdf_string(marker)))
            parts = [b"BT %.2f %.2f %.2f rg %.2f %.2f Td" % (*color, x, self.y)]
            current: bool | None = None
            for position, (word_bold, word) in enumerate(words_in_line):
                if word_bold != current:
                    parts.append(b"/F%d %.1f Tf" % (2 if word_bold else 1, size))
                    current = word_bold
                parts.append(pdf_string((" " if position else "") + word) + b" Tj")
            parts.append(b"ET")
            self.ops.append(b" ".join(parts))


def render_pdf(markdown: str, title: str) -> bytes:
    width, height = 595, 842
    layout = Layout(width, height, 60)
    body = 11
    heading_sizes = {"h1": 20, "h2": 15, "h3": 13, "h4": 11}
    for kind, text in parse_blocks(markdown):
        if kind in heading_sizes:
            size = heading_sizes[kind]
            layout.ensure(size * 3)
            layout.y -= size * 0.4 if not layout.page_is_empty else 0
            layout.paragraph(text, size, HEADING, bold=True)
            layout.y -= size * 0.3
        elif kind == "bullet":
            layout.paragraph(text, body, TEXT, indent=body * 1.3, marker="•")
        elif kind == "hr":
            layout.rule()
        elif kind == "gap":
            layout.y -= body * 0.5
        else:
            layout.paragraph(text, body, TEXT)
    total = len(layout.pages)
    for number, ops in enumerate(layout.pages, start=1):
        footer_y = 28
        ops.append(b"BT /F1 8 Tf %.2f %.2f %.2f rg %.2f %.2f Td %s Tj ET" % (*MUTED, layout.margin, footer_y, pdf_string(title)))
        label = f"{number} / {total}"
        ops.append(b"BT /F1 8 Tf %.2f %.2f %.2f rg %.2f %.2f Td %s Tj ET" % (*MUTED, width - layout.margin - text_width(label, 8, False), footer_y, pdf_string(label)))
    return build_pdf(layout.pages, width, height, title)


def build_pdf(pages: list[list[bytes]], width: float, height: float, title: str) -> bytes:
    objects: list[bytes] = [b"", b""]  # catalog and page tree are filled in once page ids are known

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    regular = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    info = add(b"<< /Title %s /Producer (Knowledge Transfer Lab) >>" % pdf_string(title))
    page_ids = []
    for ops in pages:
        stream = b"\n".join(ops)
        contents = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        page_ids.append(add(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
            % (width, height, regular, bold, contents)
        ))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % page for page in page_ids), len(page_ids))
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(output)
    output += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    output += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    output += b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n" % (len(objects) + 1, info, xref)
    output += b"%%EOF\n"
    return bytes(output)
