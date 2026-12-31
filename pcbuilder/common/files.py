"""Replace files in one step, and notice when others replace them."""
from __future__ import annotations

import os
from pathlib import Path
import secrets
from typing import Any, Optional, Tuple, Union

AnyPath = Union[str, Path]


def write_atomically(path: AnyPath, data: Union[str, bytes]) -> None:
    """Write text (as UTF-8) or bytes, so that readers never see a part of it. A failure leaves the previous file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A unique name keeps concurrent writers, including other processes, apart.
    temporary = path.with_name(f'{path.name}.{secrets.token_hex(8)}.tmp')
    try:
        with open(temporary, 'xb') as output:
            output.write(data.encode('utf-8') if isinstance(data, str) else data)
            # Otherwise a power failure can leave the new name with no content.
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def file_version(path: AnyPath) -> Optional[Tuple[int, int, int]]:
    """Return a value that differs once the file is written or replaced, or None if there is no such file."""
    try:
        stat = Path(path).stat()
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


def file_stamp(path: AnyPath) -> Tuple[Any, ...]:
    """Return a cache key for what a file holds now. A file that cannot be examined counts as missing."""
    try:
        return str(path), file_version(path)
    except OSError:
        return str(path), None
