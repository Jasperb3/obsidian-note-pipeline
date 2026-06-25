from __future__ import annotations

import hashlib
import logging
import shutil
import signal
import sys
import time
from pathlib import Path

import frontmatter

from .config import get_config
from .enhance import enhance
from . import state

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

_shutdown_requested = False


def _handle_signal(signum, frame):
    global _shutdown_requested
    logger.info(f"Signal {signum} received — finishing current file then shutting down")
    _shutdown_requested = True


def run():
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    config = get_config()
    inbox_path = config.inbox_path
    inbox_processed = config.inbox_processed_path
    inbox_failed = inbox_path / "_failed"

    logger.info(f"Watcher started — polling {inbox_path} every {config.watcher.poll_interval_seconds}s")

    while not _shutdown_requested:
        try:
            _poll(config, inbox_path, inbox_processed, inbox_failed)
        except Exception as e:
            logger.error(f"Unhandled error in poll loop: {e}", exc_info=True)

        # Sleep in small increments so SIGTERM is handled promptly
        for _ in range(config.watcher.poll_interval_seconds * 2):
            if _shutdown_requested:
                break
            time.sleep(0.5)

    logger.info("Watcher shut down cleanly")


def _poll(config, inbox_path: Path, inbox_processed: Path, inbox_failed: Path):
    inbox_processed.mkdir(parents=True, exist_ok=True)
    inbox_failed.mkdir(parents=True, exist_ok=True)

    for file in sorted(inbox_path.glob("*.md")):
        if _shutdown_requested:
            break

        # Skip if already recorded as processed with same content
        if state.is_processed(file.name):
            # Still check hash — file may have been updated
            try:
                content = file.read_text(encoding="utf-8")
            except (UnicodeDecodeError, PermissionError, FileNotFoundError):
                continue
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            if state.get_content_hash(file.name) == content_hash:
                continue
            # Hash changed — re-process updated file
            logger.info(f"Content changed, re-processing: {file.name}")

        # iCloud sync guard: file must be old enough and large enough
        try:
            stat = file.stat()
        except FileNotFoundError:
            continue

        age = time.time() - stat.st_mtime
        if age < config.watcher.min_file_age_seconds:
            logger.debug(f"Skipping {file.name}: too new ({age:.1f}s < {config.watcher.min_file_age_seconds}s)")
            continue

        if stat.st_size < config.watcher.min_file_size_bytes:
            logger.debug(f"Skipping {file.name}: too small ({stat.st_size}B)")
            continue

        # Read content — fails if iCloud placeholder not yet downloaded
        try:
            content = file.read_text(encoding="utf-8")
        except (UnicodeDecodeError, PermissionError):
            logger.debug(f"Skipping {file.name}: unreadable (iCloud placeholder?)")
            continue
        except FileNotFoundError:
            continue

        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

        # Process the file
        logger.info(f"Processing: {file.name}")
        result = enhance(
            raw_input=str(file),
            source_hint="inbox_file",
            backend=config.default_backend,
            dry_run=False,
        )

        if result.success:
            archive_path = inbox_processed / file.name
            try:
                shutil.move(str(file), str(archive_path))
            except FileNotFoundError:
                logger.warning(f"File disappeared before archiving: {file.name}")
                continue

            state.mark_processed(
                filename=file.name,
                content_hash=content_hash,
                output_path=str(result.note_path),
                status="ok",
            )
            logger.info(f"✅ {file.name} → {result.note_path}")
            if result.warnings:
                for w in result.warnings:
                    logger.warning(f"   ⚠️  {w}")
        else:
            _move_to_failed(file, inbox_failed, result.error)
            state.mark_processed(
                filename=file.name,
                content_hash=content_hash,
                output_path=str(inbox_failed / file.name),
                status="failed",
            )
            logger.error(f"❌ {file.name} → _failed/ ({result.error})")


def _move_to_failed(file: Path, inbox_failed: Path, error: str):
    failed_path = inbox_failed / file.name
    try:
        doc = frontmatter.load(str(file))
        doc.metadata["needs_review"] = True
        doc.metadata["error"] = error
        with open(failed_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(frontmatter.dumps(doc))
        file.unlink()
    except Exception:
        try:
            shutil.move(str(file), str(failed_path))
        except FileNotFoundError:
            pass


if __name__ == "__main__":
    run()
