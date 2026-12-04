import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('media_args',Path(__file__).parents[1]/'clients/media_args.py')
media=importlib.util.module_from_spec(spec)
spec.loader.exec_module(media)

class MediaArgumentsTests(unittest.TestCase):
    def test_local_pdf_no_copy_or_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.pdf';path.write_bytes(b'%PDF-test')
            args=media.prepare_media({'recipient':'approved','kind':'document'},str(path))
            self.assertEqual(args['data'],'JVBERi10ZXN0')
            self.assertEqual(args['mime_type'],'application/pdf')
            self.assertEqual(list(Path(directory).iterdir()),[path])
            self.assertEqual(path.read_bytes(),b'%PDF-test')
            self.assertNotIn(args['data'],str(media.dry_run_summary(args)))
    def test_reject_empty_and_oversize(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'report.pdf'
            for data in (b'',b'12345'):
                path.write_bytes(data)
                with patch.object(media,'MAX_INLINE_BYTES',4):
                    with self.assertRaises(ValueError):media.prepare_media({'recipient':'approved','kind':'document'},str(path))
    def test_sources_exclusive(self):
        with self.assertRaises(ValueError):media.prepare_media({'recipient':'approved','kind':'document','source_url':'https://example.com/file'},'unused')
        with self.assertRaises(ValueError):media.prepare_media({'recipient':'approved','kind':'document','data':'abc','path':'x'})
    def test_url_summary_hides_private_values(self):
        args=media.prepare_media({'recipient':'private','kind':'document','source_url':'https://example.com/secret','file_name':'x.pdf','caption':'private'})
        summary=str(media.dry_run_summary(args))
        self.assertNotIn('private',summary);self.assertNotIn('secret',summary)

if __name__=='__main__':unittest.main()
