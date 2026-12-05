import sqlite3
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_sqlite_integrity import verify_sqlite_image


class SQLiteImageTests(unittest.TestCase):
    def test_invalid_input_rejected(self):
        for data in (b'',b'not a database'*100,object()):
            with self.assertRaises(ValueError):verify_sqlite_image(data,lambda:None)

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_integrity_corruption_and_deadline_without_files(self):
        db=sqlite3.connect(':memory:')
        try:
            db.execute('CREATE TABLE fixture(value TEXT)')
            db.execute("INSERT INTO fixture VALUES ('private synthetic')")
            data=db.serialize()
        finally:db.close()
        verify_sqlite_image(data,lambda:None)
        wal=bytearray(data);wal[18]=wal[19]=2
        verify_sqlite_image(wal,lambda:None)
        self.assertEqual(wal[18:20],b'\x02\x02')
        broken=bytearray(data);broken[100]=0
        with self.assertRaises(ValueError):verify_sqlite_image(broken,lambda:None)
        def expired():raise TimeoutError()
        with self.assertRaises(ValueError):verify_sqlite_image(data,expired)


if __name__=='__main__':unittest.main()
