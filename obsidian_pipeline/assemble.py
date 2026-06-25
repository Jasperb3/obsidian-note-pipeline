from __future__ import annotations

import re
from datetime import date
from typing import List, Optional

import frontmatter


def _normalize_section_body(md: str, header: str) -> str:
    """Make a model-generated section body safe to nest under its H2.

    Local models often (a) re-emit the section's own heading despite being told
    not to, (b) use H1/H2 for subsections, and (c) regenerate the whole section
    twice in one completion. This strips the duplicated section header, demotes
    stray H1/H2 to H3, and truncates a regenerated restart.
    """
    header_re = re.compile(rf"^#{{1,6}}\s+{re.escape(header)}\s*$", re.IGNORECASE)
    h12_re = re.compile(r"^(#{1,2})\s+(.+?)\s*$")

    cleaned: List[str] = []
    for ln in md.splitlines():
        if header_re.match(ln.strip()):
            continue  # drop the model's duplicate of the section header
        m = h12_re.match(ln)
        cleaned.append(f"### {m.group(2)}" if m else ln)

    # Truncate a regenerated restart: if the first "### " subsection reappears.
    first_sub: Optional[str] = None
    for i, ln in enumerate(cleaned):
        if ln.startswith("### "):
            if first_sub is None:
                first_sub = ln
            elif ln == first_sub:
                cleaned = cleaned[:i]
                break

    return "\n".join(cleaned).strip()


def sanitize_filename(title: str) -> str:
    """Strip characters unsafe for filenames; cap at 80 chars."""
    cleaned = re.sub(r"[^\w\s\-]", "", title, flags=re.UNICODE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # Remove any remaining non-ASCII that sneaked through (emoji, etc.)
    cleaned = re.sub(r"[^\x00-\x7F]", "", cleaned).strip()
    return cleaned[:80]


def assemble_note(
    classify_response: dict,
    validated: dict,
    warnings: List[str],
    summary_md: str = "",
    take_md: str = "",
    source_line: str = "",
    source_value: str = "",
    moc_title: Optional[str] = None,
) -> str:
    """
    Build the complete markdown note string from validated LLM output.

    validated keys: folder, tags, unknown_tags, status, needs_pending_review
    classify_response keys: title, related, aliases
    summary_md: faithful "Source Summary" body (markdown, ### subsections)
    take_md: interpretive "My Take" body (markdown); omitted if empty
    source_line: e.g. "**Source:** [domain](url)" placed under the H1
    source_value: raw url/path stored in frontmatter as `source`
    """
    today = date.today().isoformat()

    title = classify_response.get("title", "Untitled")
    summary_md = _normalize_section_body(summary_md or "", "Source Summary")
    take_md = _normalize_section_body(take_md or "", "My Take")
    related = classify_response.get("related", [])
    aliases = classify_response.get("aliases", [])

    tags = validated["tags"]
    status = validated["status"]
    needs_pending_review = validated.get("needs_pending_review", False)
    unknown_tags = validated.get("unknown_tags", [])

    # Build frontmatter metadata
    meta: dict = {
        "title": title,
        "created": today,
        "modified": today,
        "tags": tags,
        "status": status,
    }
    if source_value:
        meta["source"] = source_value
    if aliases:
        meta["aliases"] = aliases
    if warnings:
        meta["needs_review"] = True
    if needs_pending_review:
        meta["pending_review"] = True
        if unknown_tags:
            meta["pending_tags"] = unknown_tags

    # Build MOC link list — add auto MOC for known prefixes
    moc_links: List[str] = []
    if moc_title:
        moc_links.append(moc_title)

    # Build Related Notes section
    # Combine: explicit related + MOC links (deduplicated)
    all_related = list(related)
    for moc in moc_links:
        if moc not in all_related:
            all_related.append(moc)

    related_section = ""
    if all_related:
        links = "\n".join(f"- [[{r}]]" for r in all_related)
        related_section = f"\n\n## Related Notes\n\n{links}"

    # Build the body sections
    sections: List[str] = []
    if source_line:
        sections.append(source_line.strip())
    if summary_md:
        sections.append(f"## Source Summary\n\n{summary_md}")
    if take_md:
        sections.append(f"## My Take\n\n{take_md}")
    body = "\n\n".join(sections)

    # Assemble full document
    doc = frontmatter.Post(content="", **meta)
    frontmatter_str = frontmatter.dumps(doc)
    # frontmatter.dumps includes the content after the closing ---
    # We need to strip that trailing empty content and build manually
    # Split at closing --- to get just the frontmatter block
    parts = frontmatter_str.split("---", 2)
    fm_block = f"---{parts[1]}---"

    note = f"{fm_block}\n\n# {title}\n\n{body}{related_section}\n"
    return note
