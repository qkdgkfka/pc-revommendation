"""Connections that read a database: they change nothing and do not disturb a writer."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from threading import Event, Thread
import time
import unittest

from pcbuilder.common.sqlite import open_for_reading


class ReadingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'pc.db'
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('CREATE TABLE prices (price INTEGER)')
            conn.executemany('INSERT INTO prices VALUES (?)', [(price,) for price in range(20000)])

    def test_reading_cannot_change_or_create_a_database(self):
        with closing(open_for_reading(self.path)) as conn:
            self.assertEqual(20000, conn.execute('SELECT COUNT(*) FROM prices').fetchone()[0])
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute('DELETE FROM prices')
        missing = self.path.with_name('missing.db')
        with self.assertRaises(sqlite3.OperationalError):
            open_for_reading(missing)
        self.assertFalse(missing.exists())

    def test_a_write_protected_database_can_be_read(self):
        self.path.chmod(0o444)
        with closing(open_for_reading(self.path)) as conn:
            self.assertEqual(20000, conn.execute('SELECT COUNT(*) FROM prices').fetchone()[0])

    def test_prices_can_be_stored_while_others_read(self):
        stop, problems = Event(), []

        def read():
            while not stop.is_set():
                try:
                    with closing(open_for_reading(self.path, timeout=20)) as conn:
                        conn.execute('SELECT SUM(price) FROM prices').fetchone()
                except sqlite3.Error as error:
                    problems.append(error)
                time.sleep(.002)

        readers = [Thread(target=read) for _ in range(3)]
        for reader in readers:
            reader.start()
        try:
            for _ in range(500):
                with closing(sqlite3.connect(self.path, timeout=20)) as conn, conn:
                    conn.execute('INSERT INTO prices VALUES (1)')
        finally:
            stop.set()
            for reader in readers:
                reader.join()
        self.assertEqual([], problems)


if __name__ == '__main__':
    unittest.main()
