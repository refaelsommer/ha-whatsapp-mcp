"""Exercise the private worker stream with generated MP4s, without WhatsApp."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPResponse
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'whatsapp_mcp'))
from video_preview import VideoJobs, fetch_video
from named_chat_reads import ApprovedChatReads, CHAT_MEDIA


def clip(size):
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'fixture.mp4'
        subprocess.run([
            'ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'lavfi',
            '-i', f'testsrc2=size={size}:rate=15', '-t', '5', '-c:v', 'mpeg4',
            '-q:v', '2', '-threads', '1', str(path),
        ], check=True, timeout=20)
        return path.read_bytes()


class VideoPreview(unittest.TestCase):
    def fetch(self, body, *, status=200, mime='video/mp4', length=None):
        size = len(body) if length is None else length
        headers = (f'HTTP/1.1 {status} Fixture\r\nContent-Type: application/octet-stream\r\n'
                   f'Content-Length: {size}\r\nX-Media-Type: {mime}\r\n\r\n')
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(headers.encode() + body)
        response = HTTPResponse(sock)
        response.begin()
        client = Mock(token='private-fixture-token')
        conn = client.connection.return_value
        conn.getresponse.return_value = response
        result = fetch_video(client, 'example@g.us', 'test-id')
        conn.request.assert_called_once()
        args, kwargs = conn.request.call_args
        self.assertEqual(args[:2], ('POST', '/media-download'))
        self.assertEqual(json.loads(kwargs['body'] if 'body' in kwargs else args[2]),
                         {'chat_jid': 'example@g.us', 'message_id': 'test-id'})
        auth = kwargs['headers'] if 'headers' in kwargs else args[3]
        self.assertEqual(auth['Authorization'], 'Bearer ' + client.token)
        conn.close.assert_called_once()
        self.assertNotIn(client.token, json.dumps(result))
        return result

    @unittest.skipUnless(shutil.which('ffmpeg'), 'requires the packaged ffmpeg binary')
    def test_small_and_large_non_faststart_mp4(self):
        for size, small in [('160x120', True), ('960x540', False)]:
            with self.subTest(size=size):
                video = clip(size)
                # The MP4 index lives after the payload. A pipe-only decoder
                # cannot seek back to the frames once it reaches the index.
                self.assertGreater(video.index(b'moov'), video.index(b'mdat'))
                if small:
                    self.assertLess(len(video), 1024 * 1024)
                else:
                    self.assertGreater(len(video), 2 * 1024 * 1024)
                response = self.fetch(video)
                self.assertFalse(response.get('isError'))
                blocks = response['content']
                resources = [b['resource'] for b in blocks if b['type'] == 'resource']
                if small:
                    self.assertEqual(len(resources), 1)
                    self.assertEqual(resources[0]['mimeType'], 'video/mp4')
                    self.assertEqual(base64.b64decode(resources[0]['blob'], validate=True), video)
                else:
                    self.assertEqual(resources, [])
                    self.assertLess(len(json.dumps(response).encode()), 2 * 1024 * 1024)
                images = [b for b in blocks if b['type'] == 'image']
                self.assertTrue(images)
                for image in images:
                    self.assertEqual(image['mimeType'], 'image/jpeg')
                    jpeg = base64.b64decode(image['data'], validate=True)
                    self.assertTrue(jpeg.startswith(b'\xff\xd8') and jpeg.endswith(b'\xff\xd9'))
                meta, = [json.loads(b['text']) for b in blocks if b['type'] == 'text']
                self.assertEqual(meta['bytes'], len(video))
                self.assertEqual(meta['sha256'], hashlib.sha256(video).hexdigest())
                self.assertEqual(meta['frames'], len(images))
                self.assertEqual(meta['original_included'], small)
                self.assertTrue(meta['visual_samples_only'])
                self.assertAlmostEqual(meta['duration_seconds'], 5, places=1)
                offsets = meta['sample_seconds']
                self.assertEqual(len(offsets), len(images))
                self.assertGreater(len(offsets), 1)
                self.assertEqual(sorted(set(offsets)), offsets)
                self.assertEqual(offsets[0], 0)
                self.assertLess(offsets[-1], meta['duration_seconds'])

    def test_approved_video_rechecks_visibility_and_grant(self):
        worker = Mock(token='fixture')
        jid, mid = 'example@g.us', 'test-id'
        binding = ('person-a', 'generation', 'CHAT_example')
        args = dict(alias=binding[2], message_id=mid)
        preview = dict(content=[dict(type='image', data='fixture')])
        for visibility, grants, expected in [
                (['video', 'video'], [worker, worker, worker], None),
                ([], [None], 'READ_NOT_GRANTED'),
                ([None], [worker], 'ATTACHMENT_UNAVAILABLE'),
                (['video'], [worker, None], 'READ_NOT_GRANTED'),
                (['video', None], [worker, worker], 'ATTACHMENT_UNAVAILABLE'),
                (['video', 'image'], [worker, worker], 'ATTACHMENT_UNAVAILABLE'),
                (['video', 'video'], [worker, worker, None], 'READ_NOT_GRANTED')]:
            with self.subTest(visibility=visibility, expected=expected):
                archive = Mock(side_effect=visibility)
                reader = ApprovedChatReads(None, None, *binding[:2], None, archive, None)
                reader._authorized_worker = Mock(side_effect=grants)
                with patch('video_preview.fetch_video', return_value=preview) as fetch:
                    result = reader.read_media(CHAT_MEDIA, args, binding, jid)
                if len(visibility) == 2:
                    fetch.assert_called_once()
                    self.assertEqual(fetch.call_args.args[1:], (jid, mid))
                else:
                    fetch.assert_not_called()
                if expected:
                    self.assertTrue(result['isError'])
                    self.assertEqual(result['structuredContent']['error_code'], expected)
                    self.assertNotIn('fixture', json.dumps(result))
                else:
                    self.assertEqual(result, preview)

    def test_slow_concurrent_reads_share_one_worker_download(self):
        jobs = VideoJobs()
        worker, client = Mock(), Mock()
        jid, mid = 'example@g.us', 'test-id'
        started, release = Event(), Event()
        preview = dict(content=[dict(type='image', data='first-worker')])

        def slow_fetch(*_):
            started.set()
            if not release.wait(5):
                raise TimeoutError('test did not release download')
            return preview

        with patch('video_preview.fetch_video', side_effect=slow_fetch) as fetch:
            with patch('video_preview.WAIT_SECONDS', 0.05), ThreadPoolExecutor(2) as pool:
                try:
                    first = pool.submit(jobs.read, worker, client, jid, mid)
                    self.assertTrue(started.wait(2))
                    second = pool.submit(jobs.read, worker, client, jid, mid)
                    for future in (first, second):
                        pending = future.result(timeout=2)
                        self.assertEqual(pending['structuredContent']['error_code'], 'VIDEO_PREPARING')
                        self.assertGreater(pending['structuredContent']['retry_after_seconds'], 0)
                        self.assertNotIn('first-worker', json.dumps(pending))
                    for target in [('other@g.us', mid), (jid, 'other')]:
                        busy = jobs.read(worker, client, *target)
                        self.assertEqual(busy['structuredContent']['error_code'], 'VIDEO_BUSY')
                finally:
                    release.set()
            # A follow-up uses a fresh client for the same live worker.
            self.assertEqual(jobs.read(worker, Mock(), jid, mid), preview)
            fetch.assert_called_once_with(client, jid, mid)

    def test_unused_preview_expires(self):
        jobs = VideoJobs()
        ready = Event()
        with patch('video_preview.WAIT_SECONDS',0), patch('video_preview.READY_SECONDS',0.01), \
                patch('video_preview.fetch_video',side_effect=lambda *_: ready.wait(2)):
            response = jobs.read(Mock(), Mock(), 'example@g.us', 'fixture')
            self.assertEqual(response['structuredContent']['state'],'processing')
            with jobs.lock:
                done = jobs.current['done']
            ready.set()
            self.assertTrue(done.wait(1))
            Event().wait(0.1)
            with jobs.lock:
                self.assertIsNone(jobs.current)

    def test_worker_replacement_cannot_consume_pending_result(self):
        jobs = VideoJobs()
        old, new = Mock(), Mock()
        old_client, new_client = Mock(), Mock()
        jid, mid = 'example@g.us', 'test-id'
        release, finished = Event(), Event()

        def fetch(client, *args):
            if client is old_client:
                if not release.wait(5):
                    raise TimeoutError('test did not release download')
                finished.set()
                return dict(content=[dict(type='image', data='old-worker')])
            return dict(content=[dict(type='image', data='new-worker')])

        with patch('video_preview.fetch_video', side_effect=fetch):
            with patch('video_preview.WAIT_SECONDS', 0.05):
                try:
                    pending = jobs.read(old, old_client, jid, mid)
                    self.assertEqual(pending['structuredContent']['error_code'], 'VIDEO_PREPARING')
                finally:
                    release.set()
            self.assertTrue(finished.wait(2))
            result = jobs.read(new, new_client, jid, mid)
            self.assertEqual(result['structuredContent']['error_code'], 'VIDEO_BUSY')
            self.assertNotIn('old-worker', json.dumps(result))
            self.assertEqual(jobs.read(old, old_client, jid, mid)['content'][0]['data'], 'old-worker')
            self.assertEqual(jobs.read(new, new_client, jid, mid)['content'][0]['data'], 'new-worker')

    def test_binary_stream_length_ceiling(self):
        limit = 800 * 1024 * 1024
        for length, error in [(limit, 'VIDEO_INCOMPLETE'), (limit + 1, 'VIDEO_TOO_LARGE')]:
            with self.subTest(length=length):
                result = self.fetch(b'short', length=length)
                self.assertEqual(result['structuredContent']['error_code'], error)

    def test_invalid_or_failed_download_never_returns_partial_media(self):
        for options in [dict(status=422), dict(status=429),
                        dict(length=1024), dict(mime='text/html'), {}]:
            with self.subTest(options=options):
                result = self.fetch(b'invalid-media-fixture', **options)
                self.assertTrue(result['isError'])
                self.assertTrue(result['structuredContent']['error_code'])
                self.assertTrue(all(block['type'] == 'text' for block in result['content']))
                self.assertNotIn('invalid-media-fixture', json.dumps(result))


if __name__ == '__main__':
    unittest.main()
