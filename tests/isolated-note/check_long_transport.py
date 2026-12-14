"""Local 100 MiB transport only. Synthetic WAV, real loopback MCP, fake provider."""
from base64 import b64decode
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import sys
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'single_app'))
import check_audio_transfer as fixture


PAGE = 5 * fixture.MiB
SIZE = 20 * PAGE


class LongTransfer(unittest.TestCase):
    def test_resume_download(self):
        case = fixture.Transfer()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.addCleanup(case.tearDown)
        case.setup_source(SIZE)
        started, resume = Event(), Event()

        def delayed_download():
            started.set()
            if not resume.wait(5):
                raise TimeoutError
            return case.body

        case.connection.getresponse.side_effect = delayed_download
        catalog = Mock()
        catalog.call_tool.side_effect = lambda name, args: case.read(**args)
        token = secrets.token_hex(32)
        audio = case.reader.audio
        with fixture.CloudServer(0, token, catalog) as server, patch.object(fixture.Handler, 'trace'):
            thread = Thread(target=server.serve_forever, args=(0.01,))
            thread.start()

            def request(offset, interrupt=False):
                args = dict(alias=case.binding[2], message_id='source', audio_output='base64',
                            byte_offset=offset, byte_limit=PAGE)
                params = dict(name='person_a__'+fixture.CHAT_MEDIA, arguments=args)
                body = dict(jsonrpc='2.0', id=1, method='tools/call', params=params)
                headers = {'Authorization': 'Bearer '+token, 'Content-Type': 'application/json'}
                with closing(HTTPConnection(*server.server_address, timeout=10)) as conn:
                    conn.request('POST', '/mcp', json.dumps(body), headers)
                    if interrupt:
                        self.assertTrue(started.wait(3))
                        conn.sock.settimeout(0.05)
                        with self.assertRaises(TimeoutError):
                            conn.getresponse()
                        return
                    reply = json.load(conn.getresponse())['result']
                    self.assertNotIn('base64', reply['content'][0]['text'])
                    return reply['structuredContent']

            try:
                begin = monotonic()
                with patch.object(fixture.transfer, 'WAIT_SECONDS', 0.25):
                    request(0, interrupt=True)
                    job = audio.current
                    self.assertFalse(job['ready'].is_set())
                    pending = request(0)
                    self.assertEqual(pending['error_code'], 'AUDIO_PREPARING')
                resume.set()
                sleep(pending['retry_after_seconds'])
                self.assertIs(audio.current, job)
                self.assertTrue(job['ready'].wait(5))
                invalid = request(2 * PAGE)
                self.assertEqual(invalid['error_code'], 'AUDIO_OFFSET_INVALID')
                self.assertNotIn('base64', invalid)
                self.assertEqual(job['cursor'], 0)
                digest = sha256()
                ready = monotonic()
                for offset in range(0, SIZE, PAGE):
                    self.assertIs(audio.current, job)
                    page = request(offset)
                    data = b64decode(page['base64'], validate=True)
                    self.assertEqual((page['bytes'], page['byte_offset'], page['byte_count'],
                                      len(data), page['mime_type']), (SIZE, offset, PAGE, PAGE, 'audio/wav'))
                    self.assertEqual(sha256(data).hexdigest(), page['chunk_sha256'])
                    self.assertEqual(page['sha256'], case.body.digest.hexdigest())
                    digest.update(data)
                    end = offset + PAGE
                    self.assertEqual(page['complete'], end == SIZE)
                    self.assertEqual(page.get('next_byte_offset'), end if end < SIZE else None)
                done = monotonic()
                self.assertEqual(digest.digest(), case.body.digest.digest())
                self.assertEqual(case.body.pos, SIZE)
                self.assertIsNone(audio.current)
                while not job['source'].closed and monotonic() - done < 2:
                    sleep(0.01)
                self.assertTrue(job['source'].closed)
                self.assertEqual(request(PAGE)['error_code'], 'AUDIO_TRANSFER_EXPIRED')
                case.connection.request.assert_called_once()
                print(json.dumps(dict(pages=SIZE//PAGE, byte_count=SIZE, sha256=digest.hexdigest(),
                                      pages_s=round(done-ready, 3), total_s=round(done-begin, 3))))
            finally:
                resume.set()
                server.shutdown()
                thread.join(2)
                self.assertFalse(thread.is_alive())


if __name__ == '__main__':
    unittest.main()
