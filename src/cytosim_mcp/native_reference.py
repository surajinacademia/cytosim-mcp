"""Offline, digest-verified access to the exact upstream distribution used by conda-forge."""

import hashlib
import io
import os
import sys
import tarfile
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

VERSION = "1.0.5"
FILENAME = f"cytosim-{VERSION}.tar.gz"
SOURCE_URL = f"https://pypi.org/packages/source/c/cytosim/{FILENAME}"
DIGEST = "8fc262040ebb6a3589a4ba858e9351500912f78e5fec2236a19f4a75a60de454"
INSTALL = "python -m cytosim_mcp.catalog --install-reference"


def archive_path() -> Path:
    return Path(
        os.environ.get(
            "CYTOSIM_REFERENCE_ARCHIVE", Path(sys.prefix) / "share" / "cytosim" / FILENAME
        )
    )


def verify(payload: bytes) -> None:
    if hashlib.sha256(payload).hexdigest() != DIGEST:
        raise ValueError(f"Cytosim reference digest mismatch. Expected {DIGEST}.")


def install(source: Path | None = None) -> Path:
    destination = archive_path()
    if destination.is_file():
        verify(destination.read_bytes())
        return destination
    if source is None:
        with urlopen(SOURCE_URL, timeout=45) as response:
            payload = response.read(4 * 1024 * 1024)
    else:
        payload = source.read_bytes()
    verify(payload)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        stream.write(payload)
        temporary = Path(stream.name)
    try:
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


@lru_cache(maxsize=1)
def _texts(path: Path, modified: int, size: int) -> dict[str, list[str]]:
    payload = path.read_bytes()
    verify(payload)
    texts = {}
    prefix = f"cytosim-{VERSION}/"
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for member in archive:
            if member.isfile():
                data = archive.extractfile(member).read()
                if b"\0" in data:
                    continue
                try:
                    contents = data.decode("utf-8")
                except UnicodeDecodeError:
                    contents = data.decode("latin-1")
                texts[member.name.removeprefix(prefix)] = contents.splitlines()
    return texts


def source_files() -> dict[str, list[str]]:
    path = archive_path()
    if not path.is_file():
        raise FileNotFoundError(f"Install the pinned upstream source with: {INSTALL}")
    stat = path.stat()
    return _texts(path, stat.st_mtime_ns, stat.st_size)


def page(items: list, offset: int, limit: int) -> dict:
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Use offset >= 0 and a limit between 1 and 100.")
    return {
        "total": len(items),
        "offset": offset,
        "next_offset": offset + limit if offset + limit < len(items) else None,
        "items": items[offset : offset + limit],
    }


def reference(path: str = "", query: str = "", offset: int = 0, limit: int = 20) -> dict:
    """List package files, search a literal across them, or page through one file's lines."""
    files = source_files()
    file, separator, number = path.rpartition(":")
    if separator and number.isdecimal() and file in files:
        path = file
        if offset == 0 and not query:
            offset = int(number) - 1
    if path and path not in files:
        raise ValueError(
            "Unknown source path. List files with read_reference or use a discover source path."
        )
    if query:
        needle = query.casefold()
        matches = [
            {"path": name, "line": index, "text": line}
            for name in ([path] if path else sorted(files))
            for index, line in enumerate(files[name], 1)
            if needle in line.casefold()
        ]
    elif path:
        matches = [{"line": index, "text": line} for index, line in enumerate(files[path], 1)]
    else:
        matches = [{"path": name, "lines": len(files[name])} for name in sorted(files)]
    return {"source_sha256": DIGEST, "path": path, **page(matches, offset, limit)}
