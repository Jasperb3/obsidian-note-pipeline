from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from .vault_index import MultiVaultIndex, _normalise, build_multi_index

_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_WIKILINK_RE = re.compile(r"(!?)\[\[([^\]\r\n]+?)\]\]")
_FRAGMENT_RE = re.compile(r"^(.*?)([#^].*)$", re.DOTALL)

_ORPHAN_EXEMPT_FILENAMES = {"index.md", "_index.md", "overview.md", "dashboard.md"}
_MOC_TITLE_RE = re.compile(r"^MAP - ", re.IGNORECASE)


@dataclass
class WikiLink:
    raw: str
    target: str
    alias: Optional[str]
    file_part: str
    fragment: Optional[str]
    is_embed: bool
    source_path: Path
    line_no: int


@dataclass
class LintReport:
    dead_links: List[WikiLink] = field(default_factory=list)
    ambiguous_links: List[WikiLink] = field(default_factory=list)
    orphans: List[Path] = field(default_factory=list)

    @property
    def has_findings(self) -> bool:
        return bool(self.dead_links or self.ambiguous_links or self.orphans)


def _mask_code(text: str) -> str:
    """Blank out fenced/inline code so wikilinks inside them are never scanned."""

    def _blank(match: "re.Match[str]") -> str:
        return re.sub(r"[^\n]", " ", match.group(0))

    text = _FENCE_RE.sub(_blank, text)
    text = _INLINE_CODE_RE.sub(_blank, text)
    return text


def _split_alias(raw: str) -> Tuple[str, Optional[str]]:
    """Split on the first unescaped '|'; a '\\|' is an escaped pipe, not a separator."""
    i = 0
    n = len(raw)
    while i < n:
        if raw[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if raw[i] == "|":
            return raw[:i].strip(), raw[i + 1:].strip()
        i += 1
    return raw.strip(), None


def _split_fragment(target: str) -> Tuple[str, Optional[str]]:
    """Split 'Note#Heading' / 'Note^blockid' into (file_part, fragment)."""
    m = _FRAGMENT_RE.match(target)
    if not m:
        return target, None
    return m.group(1).strip(), m.group(2)


def _strip_md_suffix(s: str) -> str:
    return s[:-3] if s.lower().endswith(".md") else s


def _extract_wikilinks(text: str, source_path: Path) -> List[WikiLink]:
    masked = _mask_code(text)
    links = []
    for m in _WIKILINK_RE.finditer(masked):
        is_embed = m.group(1) == "!"
        raw_target = m.group(2)
        target, alias = _split_alias(raw_target)
        file_part, fragment = _split_fragment(target)
        line_no = masked.count("\n", 0, m.start()) + 1
        links.append(WikiLink(
            raw=m.group(0),
            target=target,
            alias=alias,
            file_part=file_part,
            fragment=fragment,
            is_embed=is_embed,
            source_path=source_path,
            line_no=line_no,
        ))
    return links


def _resolve(file_part: str, multi_index: MultiVaultIndex) -> str:
    """Returns 'ok' | 'dead' | 'ambiguous'."""
    if not file_part:
        return "ok"  # same-note heading/block link — out of scope for v1
    norm = _normalise(_strip_md_suffix(file_part))
    matches = multi_index.get(norm, [])
    if not matches:
        return "dead"
    if len(matches) > 1:
        return "ambiguous"
    return "ok"


def _is_exempt_filename(path: Path) -> bool:
    return path.name.lower() in _ORPHAN_EXEMPT_FILENAMES


def _is_moc_title(exact_title: str) -> bool:
    return bool(_MOC_TITLE_RE.match(exact_title.strip()))


def _is_orphan_excluded(exact_title: str, path: Path) -> bool:
    return _is_exempt_filename(path) or _is_moc_title(exact_title)


def _find_orphans(multi_index: MultiVaultIndex, all_links: List[WikiLink]) -> List[Path]:
    linked_norms = set()
    for link in all_links:
        if link.file_part:
            linked_norms.add(_normalise(_strip_md_suffix(link.file_part)))

    orphans = []
    for norm, entries in multi_index.items():
        for exact_title, path in entries:
            if norm in linked_norms:
                continue
            if _is_orphan_excluded(exact_title, path):
                continue
            orphans.append(path)
    return sorted(orphans)


def lint_vault(vault_path: Path) -> LintReport:
    """Read-only vault scan for broken/ambiguous wikilinks and orphaned notes."""
    multi_index = build_multi_index(vault_path)
    report = LintReport()
    all_links: List[WikiLink] = []

    for entries in multi_index.values():
        for _exact_title, path in entries:
            text = path.read_text(encoding="utf-8", errors="replace")
            links = _extract_wikilinks(text, path)
            all_links.extend(links)
            for link in links:
                status = _resolve(link.file_part, multi_index)
                if status == "dead":
                    report.dead_links.append(link)
                elif status == "ambiguous":
                    report.ambiguous_links.append(link)

    report.orphans = _find_orphans(multi_index, all_links)
    return report
