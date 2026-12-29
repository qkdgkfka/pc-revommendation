"""A reader that gives up on a peer that is too slow or never stops sending."""
import io
import socket
import time


class BoundedReader(io.RawIOBase):
    """Read a connection until a deadline, and optionally only a number of bytes.

    A socket timeout restarts with every packet, so a peer sending one byte at
    a time could otherwise occupy a thread indefinitely.
    """

    def __init__(self, raw, connection, deadline, max_bytes=None):
        super().__init__()
        self._raw = raw
        self._connection = connection
        self._idle_timeout = connection.gettimeout()
        self._deadline = deadline  # On the clock of time.monotonic().
        self._bytes_left = max_bytes

    def readable(self):
        return True

    def readinto(self, buffer):
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout('the other side took too long')
        if self._bytes_left is not None and self._bytes_left <= 0:
            raise OSError('the other side sent too much data')
        idle = self._idle_timeout
        self._connection.settimeout(remaining if idle is None else min(remaining, idle))
        try:
            count = self._raw.readinto(buffer)
        finally:
            self._connection.settimeout(idle)
        if self._bytes_left is not None:
            self._bytes_left -= count or 0
        return count

    def close(self):
        if not self.closed:
            self._raw.close()
        super().close()
