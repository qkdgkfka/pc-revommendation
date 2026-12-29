"""Replace files in one step, so readers never see a partial write."""
import os
import secrets
from pathlib import Path


def write_atomically(path, data):
    """Write text (as UTF-8) or bytes; a failure leaves the previous file untouched."""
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
