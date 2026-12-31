"""Files that must survive failures, concurrent writers and a full photo folder."""
import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import crawl_data
from pcbuilder import runtime
from pcbuilder.common.files import write_atomically
from pcbuilder.prices import database
from pcbuilder.products import product_images as images

JPEG = b'\xff\xd8\xff'


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'nested' / 'snapshot.json'

    def names(self):
        return sorted(entry.name for entry in self.path.parent.iterdir())

    def test_text_and_bytes_replace_the_file_and_leave_nothing_else(self):
        write_atomically(self.path, '가격')
        self.assertEqual('가격', self.path.read_text(encoding='utf-8'))
        write_atomically(self.path, b'\x00\xff')
        self.assertEqual(b'\x00\xff', self.path.read_bytes())
        self.assertEqual(['snapshot.json'], self.names())

    def test_failure_keeps_the_previous_file_and_removes_the_partial_one(self):
        write_atomically(self.path, 'previous')
        with patch('pcbuilder.common.files.os.replace', side_effect=PermissionError('in use')), self.assertRaises(PermissionError):
            write_atomically(self.path, 'next')
        self.assertEqual('previous', self.path.read_text(encoding='utf-8'))
        self.assertEqual(['snapshot.json'], self.names())

    def test_writers_running_together_never_share_a_partial_file(self):
        # A fixed temporary name let one writer publish or delete another one's data.
        both_written = threading.Barrier(2, timeout=5)
        replace = os.replace
        sources = []

        def replace_together(source, target):
            sources.append(Path(source).name)
            both_written.wait()
            with lock:
                replace(source, target)

        lock = threading.Lock()
        with patch('pcbuilder.common.files.os.replace', side_effect=replace_together):
            writers = [threading.Thread(target=write_atomically, args=(self.path, text)) for text in ('a' * 9, 'b' * 9)]
            for writer in writers:
                writer.start()
            for writer in writers:
                writer.join(5)
        self.assertEqual(2, len(set(sources)))
        self.assertIn(self.path.read_text(encoding='utf-8'), ('a' * 9, 'b' * 9))
        self.assertEqual(['snapshot.json'], self.names())


class PhotoFolderLimitTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name, value in (('DISK_CACHE_DIR', self.folder), ('DISK_CACHE_BYTES', 1000)):
            patcher = patch.object(images, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def url(number):
        return f'https://img.danuri.io/{number}.jpg'

    def store(self, number, size, age=0):
        images.persist_product_image(self.url(number), JPEG + b'x' * (size - len(JPEG)))
        path = images._disk_path(self.url(number))
        if age and path.exists():
            os.utime(path, (path.stat().st_atime, path.stat().st_mtime - age))

    def used(self):
        return sum(entry.stat().st_size for entry in self.folder.iterdir())

    def test_oldest_photos_make_room_for_new_ones(self):
        for number in range(3):
            self.store(number, 300, age=300 - 100 * number)
        self.store(3, 300)
        self.assertLessEqual(self.used(), 1000)
        self.assertIsNone(images.disk_product_image(self.url(0)))
        self.assertIsNotNone(images.disk_product_image(self.url(3)))
        self.assertIsNotNone(images.disk_product_image(self.url(2)))

    def test_any_number_of_photos_stays_under_the_limit(self):
        for number in range(40):
            self.store(number, 170)
            self.assertLessEqual(self.used(), 1000)

    def test_photos_left_by_an_earlier_run_count_towards_the_limit(self):
        for number in range(5):
            (self.folder / f'earlier{number}.img').write_bytes(JPEG + b'x' * 197)
        self.store(9, 300)
        self.assertLessEqual(self.used(), 1000)

    def test_unwritable_folder_only_costs_the_cache(self):
        with patch.object(images, 'write_atomically', side_effect=OSError('disk full')):
            self.store(1, 100)
        self.assertEqual([], list(self.folder.iterdir()))


class DatabaseConnectionTests(unittest.TestCase):
    """A connection left open keeps the file locked on Windows."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'pc.db'
        database.create_tables(self.path)

    def assert_closed(self, connection):
        with self.assertRaisesRegex(sqlite3.ProgrammingError, 'closed'):
            connection.execute('SELECT 1')

    def test_failed_read_closes_the_connection(self):
        with patch.object(runtime, 'DB_PATH', self.path), patch.object(runtime, 'DB_CACHE', {}), \
                patch.object(database, '_read_snapshot', side_effect=RuntimeError) as read, \
                self.assertRaises(RuntimeError):
            database.load_db_cache()
        self.assert_closed(read.call_args.args[0])

    def test_failed_import_closes_the_connection_and_stores_no_benchmark(self):
        table = self.path.with_name('rows.csv')
        table.write_bytes('component_name,game,avg_fps\nRTX 4090,valorant,540\n'.encode() + b'\xff\xfe')
        opened = []

        def connect(*args, **options):
            opened.append(real_connect(*args, **options))
            return opened[-1]

        real_connect = sqlite3.connect
        with patch.object(crawl_data.sqlite3, 'connect', side_effect=connect), self.assertRaises(UnicodeDecodeError):
            crawl_data.import_csv(table, self.path)
        self.assert_closed(opened[0])
        self.assertEqual([], self.rows('SELECT * FROM benchmarks'))

    def rows(self, query):
        connection = sqlite3.connect(self.path)
        try:
            return connection.execute(query).fetchall()
        finally:
            connection.close()


if __name__ == '__main__':
    unittest.main()
