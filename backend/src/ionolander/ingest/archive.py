"""Immutable raw-file archive with a checksum manifest (issue D2).

Layout::

    <root>/<source>/<product>/<year>/<doy>/<filename>
    <root>/manifest.jsonl          one JSON object per stored file (append-only)

Raw files are never modified: a stored file is made read-only, re-storing identical content is a no-op,
and different content under an existing name raises :class:`ChecksumMismatch`. Processed datasets can
therefore always be regenerated from the archive and any value traced to a file, URL and retrieval time.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

MANIFEST_NAME = "manifest.jsonl"
_CHUNK = 1 << 20


class ChecksumMismatch(Exception):
    """A file with the same archive path but different content already exists."""


@dataclass(frozen=True)
class ManifestEntry:
    source: str
    product: str
    date: str  # ISO date the file covers
    filename: str
    path: str  # POSIX path relative to the archive root
    sha256: str
    size: int
    retrieved_at: str  # ISO 8601, UTC
    url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class RawArchive:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._entries: dict[str, ManifestEntry] | None = None

    # -- layout ---------------------------------------------------------------------------------

    @property
    def manifest_path(self) -> Path:
        return self.root / MANIFEST_NAME

    def path_for(self, source: str, product: str, day: date, filename: str) -> Path:
        _check_component(source, product, filename)
        doy = day.timetuple().tm_yday
        return self.root / source / product / f"{day.year:04d}" / f"{doy:03d}" / filename

    # -- manifest -------------------------------------------------------------------------------

    def _load(self) -> dict[str, ManifestEntry]:
        if self._entries is None:
            self._entries = {}
            if self.manifest_path.exists():
                with self.manifest_path.open(encoding="utf-8") as handle:
                    for line in handle:
                        if line.strip():
                            entry = ManifestEntry(**json.loads(line))
                            self._entries[entry.path] = entry
        return self._entries

    def entries(self) -> list[ManifestEntry]:
        return list(self._load().values())

    def _append(self, entry: ManifestEntry) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.manifest_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(entry), sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._load()[entry.path] = entry

    # -- queries --------------------------------------------------------------------------------

    def find(self, source: str, product: str, day: date, filename: str) -> ManifestEntry | None:
        """Return the manifest entry if the file is archived and its checksum still matches."""
        target = self.path_for(source, product, day, filename)
        entry = self._load().get(self._relative(target))
        if entry is None or not target.is_file():
            return None
        return entry if sha256_of(target) == entry.sha256 else None

    # -- writing --------------------------------------------------------------------------------

    def store(
        self,
        *,
        source: str,
        product: str,
        day: date,
        filename: str,
        data: bytes | Path,
        url: str | None = None,
        extra: dict[str, Any] | None = None,
        retrieved_at: datetime | None = None,
        move: bool = False,
    ) -> tuple[ManifestEntry, bool]:
        """Archive ``data`` (bytes or a file path). Returns ``(entry, created)``.

        ``created`` is False when identical content was already archived. With ``move=True`` a source
        path is moved instead of copied (use it for a temporary download).
        """
        target = self.path_for(source, product, day, filename)
        relative = self._relative(target)
        target.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".part-")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                if isinstance(data, bytes):
                    handle.write(data)
                else:
                    with data.open("rb") as src:
                        shutil.copyfileobj(src, handle, _CHUNK)
            digest = sha256_of(tmp)

            existing = self._load().get(relative)
            if target.exists():
                on_disk = sha256_of(target)
                if on_disk != digest:
                    raise ChecksumMismatch(
                        f"{relative} already archived with a different checksum "
                        f"({on_disk[:12]} != {digest[:12]}); raw files are never overwritten"
                    )
                if existing is not None and existing.sha256 == digest:
                    return existing, False
                # File present but not in the manifest (interrupted earlier run): record it below.
            else:
                tmp.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
                os.replace(tmp, target)

            entry = ManifestEntry(
                source=source,
                product=product,
                date=day.isoformat(),
                filename=filename,
                path=relative,
                sha256=digest,
                size=target.stat().st_size,
                retrieved_at=(retrieved_at or datetime.now(UTC)).astimezone(UTC).isoformat(),
                url=url,
                extra=dict(extra or {}),
            )
            self._append(entry)
        finally:
            tmp.unlink(missing_ok=True)
        if move and isinstance(data, Path):
            data.unlink(missing_ok=True)
        return entry, True

    # -- verification ---------------------------------------------------------------------------

    def verify(self) -> list[str]:
        """Re-hash every archived file; return human-readable problems (empty list = healthy)."""
        problems: list[str] = []
        for entry in self.entries():
            path = self.root / entry.path
            if not path.is_file():
                problems.append(f"missing: {entry.path}")
            elif sha256_of(path) != entry.sha256:
                problems.append(f"checksum mismatch: {entry.path}")
        return problems

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


def _check_component(*parts: str) -> None:
    for part in parts:
        if not part or part in {".", ".."} or "/" in part or "\\" in part:
            raise ValueError(f"invalid archive path component: {part!r}")
