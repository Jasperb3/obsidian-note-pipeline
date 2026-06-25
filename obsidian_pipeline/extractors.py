from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

import frontmatter

_MAX_CHARS = 60_000
_DOC_EXTS = (".txt", ".md", ".markdown", ".text", ".vtt", ".srt")

# A line that starts with a capitalised name (1-4 words) followed by a colon,
# e.g. "Liam Keogh:" or "Host:" — used to detect interview/podcast transcripts.
_SPEAKER_RE = re.compile(r"^\s*[A-Z][\w.'-]*(?: [A-Z][\w.'-]*){0,3}:\s+\S", re.MULTILINE)


def detect_source_type(raw_input: str) -> str:
    stripped = raw_input.strip()
    if "youtu.be/" in stripped or "youtube.com/watch" in stripped:
        return "youtube"
    if stripped.startswith("http://") or stripped.startswith("https://"):
        return "url"
    if _looks_like_path(stripped):
        return "file" if os.path.isfile(os.path.expanduser(stripped)) else "missing_file"
    return "text"


def _looks_like_path(s: str) -> bool:
    """Heuristic: is this a single-line local filesystem path, not free text?"""
    if not s or "\n" in s or len(s) > 4096:
        return False
    if s.startswith(("/", "~/", "./", "../")):
        return True
    if re.match(r"^[A-Za-z]:[\\/]", s):  # Windows drive, e.g. C:\ or C:/
        return True
    # Relative path with a separator and a known document extension
    if ("/" in s or "\\" in s) and s.lower().endswith(_DOC_EXTS):
        return True
    return False


def detect_content_kind(text: str) -> str:
    """Classify extracted content shape to pick prompt framing.

    Returns "transcript" (speaker-labelled dialogue), "idea" (short capture),
    or "document" (long-form prose).
    """
    t = text.strip()
    if len(_SPEAKER_RE.findall(t)) >= 3:
        return "transcript"
    if len(t) < 400:
        return "idea"
    return "document"


def extract_youtube(url: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (content, error). Uses fabric -y first, yt-dlp as fallback."""
    if shutil.which("fabric"):
        try:
            result = subprocess.run(
                ["fabric", "-y", url],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout[:_MAX_CHARS], None
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass

    # Fallback: yt-dlp subtitle extraction
    if shutil.which("yt-dlp"):
        import tempfile
        import os
        import glob

        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                subprocess.run(
                    [
                        "yt-dlp",
                        "--write-auto-sub",
                        "--skip-download",
                        "--sub-format", "vtt",
                        "--output", os.path.join(tmpdir, "%(id)s.%(ext)s"),
                        url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                vtt_files = glob.glob(os.path.join(tmpdir, "*.vtt"))
                if vtt_files:
                    raw = Path(vtt_files[0]).read_text(encoding="utf-8")
                    text = _parse_vtt(raw)
                    if text:
                        return text[:_MAX_CHARS], None
            except Exception:
                pass

    return None, "Failed to extract YouTube transcript. Ensure fabric or yt-dlp is installed."


def _parse_vtt(vtt_text: str) -> str:
    """Strip VTT timestamps and return plain text."""
    lines = []
    seen = set()
    for line in vtt_text.splitlines():
        line = line.strip()
        if not line or "-->" in line or line.startswith("WEBVTT") or line.isdigit():
            continue
        # Remove HTML tags
        import re
        line = re.sub(r"<[^>]+>", "", line)
        if line and line not in seen:
            seen.add(line)
            lines.append(line)
    return " ".join(lines)


def extract_web(url: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (content, error). Uses trafilatura."""
    try:
        import trafilatura
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return None, "Failed to extract article content"
        text = trafilatura.extract(
            downloaded,
            include_links=False,
            include_images=False,
        )
        if not text or len(text) < 200:
            return None, "Failed to extract article content (too short or empty)"
        return text[:_MAX_CHARS], None
    except Exception as e:
        return None, f"Failed to extract article content: {e}"


def extract_text(raw_input: str) -> Tuple[str, None]:
    """Passthrough for raw text input."""
    return raw_input[:_MAX_CHARS], None


def extract_file(path: str) -> Tuple[Optional[str], Optional[str]]:
    """Read a local file. Parses VTT/SRT subtitles; returns plain text otherwise."""
    p = Path(os.path.expanduser(path))
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return None, f"Failed to read file: {e}"
    if p.suffix.lower() in (".vtt", ".srt"):
        raw = _parse_vtt(raw)
    if not raw.strip():
        return None, f"File is empty: {path}"
    return raw[:_MAX_CHARS], None


def extract_inbox_file(path: str) -> Tuple[Optional[str], Optional[str]]:
    """Read inbox file, strip frontmatter, return body text."""
    try:
        doc = frontmatter.load(path)
        body = doc.content.strip()
        if not body:
            return None, f"Inbox file is empty after stripping frontmatter: {path}"
        return body[:_MAX_CHARS], None
    except Exception as e:
        return None, f"Failed to read inbox file: {e}"
