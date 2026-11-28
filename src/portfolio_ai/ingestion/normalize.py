"""Text normalisation for extracted document text.

Extraction (especially from PDFs) produces inconsistent text: ligature glyphs
("ﬁ" instead of "fi"), non-breaking spaces, invisible control and formatting
characters, Windows line endings, ragged spacing and assorted bullet symbols.
Normalising means the same words always become the same characters, which
matters for chunking, embeddings and search in later milestones.

Deliberately NOT done (too risky to get wrong silently):
- joining PDF lines into paragraphs or removing end-of-line hyphens, which
  would corrupt genuinely hyphenated words ("end-to-end");
- changing letter case or removing punctuation.
"""

import re
import unicodedata

# Bullet glyphs commonly found in resumes and reports, normalised to "- ".
_BULLETS = "•◦▪▫●○■□►▸‣⁃∙·–—"
_LEADING_BULLET = re.compile(rf"^[{re.escape(_BULLETS)}]\s*")
_HORIZONTAL_WHITESPACE = re.compile(r"[ \t]+")
_EXCESS_BLANK_LINES = re.compile(r"\n{3,}")


def _is_removable(character: str) -> bool:
    """Control (Cc) and format (Cf) characters, except newline.

    Cf includes zero-width spaces and soft hyphens, which are invisible but
    would otherwise split words ("pipe\u00adline" -> "pipeline").
    """
    if character in "\n\t":
        return False
    return unicodedata.category(character) in {"Cc", "Cf"}


def normalize_text(text: str) -> str:
    """Return a cleaned version of ``text``. Safe to apply more than once."""
    # NFKC folds compatibility characters into their plain equivalents:
    # "ﬁ" -> "fi", non-breaking space -> space, full-width "Ａ" -> "A".
    # Side effect: superscripts are flattened ("R²" -> "R2").
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if not _is_removable(ch))

    lines = []
    for line in text.split("\n"):
        line = _HORIZONTAL_WHITESPACE.sub(" ", line).strip()
        if _LEADING_BULLET.fullmatch(line):
            # A bullet glyph alone on its line (common in PDF resumes, where
            # the bullet is drawn separately from its text) carries nothing.
            line = ""
        else:
            line = _LEADING_BULLET.sub("- ", line)
        lines.append(line)

    text = "\n".join(lines)
    text = _EXCESS_BLANK_LINES.sub("\n\n", text)
    return text.strip()
