"""Write local cache and download files without exposing partial contents."""

from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_bytes_atomically(path: Path, content: bytes) -> None:
    """Replace a local file once the full content has been written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            with suppress(OSError):
                temporary_path.unlink(missing_ok=True)
