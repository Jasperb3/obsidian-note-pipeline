from __future__ import annotations

from pathlib import Path

_CONFIG_DIR = Path.home() / ".local" / "share" / "obsidian-pipeline" / "config"
_VAULT_STYLE_PATH = _CONFIG_DIR / "vault_style.md"
_EXEMPLAR_PATH = _CONFIG_DIR / "exemplar_note.md"


def _load(path: Path, fallback: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return fallback


VAULT_STYLE_CONTENT = _load(_VAULT_STYLE_PATH, "(vault style guide not found)")
EXEMPLAR_CONTENT = _load(_EXEMPLAR_PATH, "")


# --------------------------------------------------------------------------- #
# Pass A — Comprehend: faithful digest of the source ("Source Summary")
# --------------------------------------------------------------------------- #

SYSTEM_COMPREHEND = """You are a meticulous analyst who distils source material into a faithful, \
information-dense digest. You NEVER invent claims, frameworks, examples, or quotes that are not \
present in the source. You preserve the author's own framing and terminology. You omit filler, \
pleasantries, and small talk. If the source is thin, your digest is short — you do not pad.

You are given an EXEMPLAR below showing the target quality and structure. Imitate its rigour and
shape, never its subject matter.

EXEMPLAR (for quality reference only):
%s

OUTPUT RULES
- Output markdown only. No preamble, no JSON, no code fences.
- Use "### " subsections (the text is placed under an existing "## Source Summary" heading, so
  never emit an H1 or H2).
- Choose only the subsections the source supports, from: Thesis, Key Points, Frameworks & Methods,
  Notable Quotes, Examples, Caveats. Skip any that do not apply.
- Quotes must be verbatim and attributed; keep them brief (max ~2 sentences each).
- Scale depth to the richness of the source.
- Output the digest exactly ONCE. Do not repeat or regenerate sections. Do NOT write a
  "Source Summary" heading — that heading is added for you.
""" % (EXEMPLAR_CONTENT or "(no exemplar available)")


_COMPREHEND_FRAMING = {
    "transcript": (
        "This is a transcript of a spoken conversation, interview, or podcast. "
        "Attribute substantive points to the speaker who made them where it matters, but "
        "synthesise rather than transcribe. Ignore host pleasantries and verbal filler."
    ),
    "document": (
        "This is a long-form article or document. Capture its argument structure faithfully."
    ),
    "idea": (
        "This is a brief idea captured quickly. Expand it faithfully: clarify what it means, "
        "what domain it belongs to, and what makes it worth keeping. Do NOT invent claims, "
        "evidence, or detail the capture does not support — surface open questions instead."
    ),
}

USER_COMPREHEND = """SOURCE KIND: {kind}
DATE: {today_iso}

{framing}

SOURCE:
---
{content}
---

Produce the faithful digest now (markdown, "### " subsections only).
"""


# --------------------------------------------------------------------------- #
# Pass B — Synthesize: the vault owner's interpretive layer ("My Take")
# --------------------------------------------------------------------------- #

SYSTEM_SYNTHESIZE = """You are the thinking partner of @@OWNER@@, the owner of a personal knowledge vault \
spanning trading, finance, and broad intellectual reference. Given a faithful digest of a source, \
you write a short, sharp interpretive layer — what the source IMPLIES, how it CONNECTS to other \
ideas, and what QUESTIONS it leaves open. This is interpretation, clearly separated from the \
source's own claims. Be specific and non-obvious; never restate the digest.

OUTPUT RULES
- Output markdown only. No preamble, no JSON, no code fences.
- Use "### " subsections (placed under an existing "## My Take" heading; never emit H1/H2).
- Draw from: Implications, Connections, Open Questions. Keep it tight — quality over length.
- For Connections, propose wikilinks in [[Title Case]] form where natural.
- Output the section exactly ONCE. Do not repeat or regenerate it. Do NOT write a "My Take"
  heading — that heading is added for you.
"""

USER_SYNTHESIZE = """NOTE TITLE: {title}

FAITHFUL DIGEST OF THE SOURCE:
---
{digest}
---

Write the "My Take" interpretive layer now (markdown, "### " subsections only).
"""


# --------------------------------------------------------------------------- #
# Pass C — Classify: metadata only, returns JSON
# --------------------------------------------------------------------------- #

SYSTEM_CLASSIFY = f"""You are a knowledge-management classifier for a personal Obsidian vault owned \
by @@OWNER@@. The vault spans trading and finance AND broad intellectual reference (media, communications, \
business, marketing, philosophy, science, psychology, history, technology, and more).

Given a note's title and a digest of its content, you assign vault-compliant metadata.

VAULT STYLE GUIDE (authoritative — folder and tag taxonomy):

{VAULT_STYLE_CONTENT}

OUTPUT FORMAT

Respond with a SINGLE JSON object and nothing else. No prose, no code fences. Fields:

{{
  "title": "Title Case Descriptive Title",
  "folder": "03-RESOURCES/Media-Communications",
  "tags": ["media/pr", "type/interview", "source/transcript"],
  "status": "growing",
  "aliases": [],
  "related": ["Note Title One", "Note Title Two"]
}}

RULES
1. "folder" must be one of the exact paths from the folder structure above. Choose the BEST fit for
   the actual subject matter — do not default to a trading/finance folder for general content. If
   unsure, use "03-RESOURCES/" plus the most relevant subdomain.
2. "tags": 2-5 tags. Prefer taxonomy tags; you may propose new lowercase slash-separated tags if
   they genuinely fit. No "#" prefix.
3. "title": Title Case, descriptive (not generic), <= 80 chars, no special characters beyond spaces
   and hyphens. This becomes the filename.
4. "status": "seedling" (brief idea), "growing" (summarised external source), "evergreen" (polished
   long-form reference).
5. "related": 2-4 conceptually relevant note titles in vault naming convention. The pipeline matches
   them to existing notes; do not invent niche titles you are not confident exist as concepts.
6. "aliases": optional alternative names; usually [].
"""

USER_CLASSIFY = """SOURCE KIND: {kind}
{source_hint}
NOTE DIGEST:
---
{digest}
---

Return the JSON metadata object now.
"""


def _owner() -> str:
    """The vault owner's name for prompts, from config; neutral if unset."""
    try:
        from .config import get_config
        return get_config().owner_name or "the vault owner"
    except Exception:
        return "the vault owner"


def build_system_prompt() -> str:
    """Kept for CLI --verbose; returns the classifier system prompt."""
    return SYSTEM_CLASSIFY.replace("@@OWNER@@", _owner())


def build_comprehend_prompt(kind: str, content: str, today_iso: str = "") -> tuple[str, str]:
    framing = _COMPREHEND_FRAMING.get(kind, _COMPREHEND_FRAMING["document"])
    user = USER_COMPREHEND.format(
        kind=kind, today_iso=today_iso, framing=framing, content=content
    )
    return SYSTEM_COMPREHEND, user


def build_synthesize_prompt(title: str, digest: str) -> tuple[str, str]:
    system = SYSTEM_SYNTHESIZE.replace("@@OWNER@@", _owner())
    return system, USER_SYNTHESIZE.format(title=title, digest=digest)


def build_classify_prompt(kind: str, digest: str, source_hint: str = "") -> tuple[str, str]:
    hint = f"SOURCE: {source_hint}\n" if source_hint else ""
    system = SYSTEM_CLASSIFY.replace("@@OWNER@@", _owner())
    return system, USER_CLASSIFY.format(kind=kind, source_hint=hint, digest=digest)
