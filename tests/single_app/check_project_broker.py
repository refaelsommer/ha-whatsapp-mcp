"""Independent wire fixtures using a mocked HTTPS connection, no live endpoint."""
from hashlib import sha256
import hmac
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import project_broker as broker


KEY = 'x' * 32
NOW = 1_800_000_000
QUESTION = '  מה השתנה?\nבדקו את הכתובת https://other.test/  '
REQUEST = dict(project='demo', correlation='a'*32, question=QUESTION, language='he',
               nonce='b'*32, timestamp=NOW)
REQUEST_DOMAIN = b'project-broker-v1:request\n'
RESPONSE_DOMAIN = b'project-broker-v1:response\n'


def reply(request, answer):
    value = request.copy()
    digest = sha256(value.pop('question').encode('utf-8')).hexdigest()
    return dict(value, question_sha256=digest, state='final', answer=answer)


def mac(raw, domain=REQUEST_DOMAIN, key=KEY):
    return hmac.new(key.encode(), domain + raw, 'sha256').hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False).encode()


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.routes = {'demo': dict(url='https://example.test:8443/private/v1', secret=KEY)}
        self.client = broker.ProjectBroker(self.routes)
        self.https = self.enterContext(patch.object(broker, 'HTTPSConnection'))
        self.conn = self.https.return_value
        self.enterContext(patch.object(broker, 'time', return_value=NOW))
        self.enterContext(patch.object(broker.secrets, 'token_hex', return_value=REQUEST['nonce']))

    def response(self, *, status=200, raw=None, mime='application/json; charset=UTF-8',
                 signature=None, **fields):
        value = reply(REQUEST, 'פיתוח הושלם')
        value.update(fields)
        if raw is None:
            raw = encode(value)
        result = Mock(status=status, length=len(raw))
        result.read.side_effect = lambda n: raw[:n]
        headers = {'Content-Type': mime, 'X-Project-Signature':
                   mac(raw, RESPONSE_DOMAIN) if signature is None else signature}
        result.getheader.side_effect = headers.get
        self.conn.getresponse.return_value = result
        return result

    def lookup(self):
        return self.client('demo', REQUEST['correlation'], QUESTION, 'he')

    def test_bound_wire_and_configuration_snapshot(self):
        expected = sha256(json.dumps(self.routes,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(self.client.endpoint_digest, expected)
        self.routes['demo'].update(url='https://other.test',secret='y'*32)
        self.assertNotEqual(self.client.endpoint_digest,broker.ProjectBroker(self.routes).endpoint_digest)
        response = self.response()
        self.assertEqual(self.lookup(), 'פיתוח הושלם')
        self.https.assert_called_once_with('example.test',8443,timeout=45)
        self.conn.request.assert_called_once()
        method, path, raw, headers = self.conn.request.call_args.args
        self.assertEqual((method,path),('POST','/private/v1'))
        self.assertEqual(json.loads(raw),REQUEST)
        self.assertEqual(headers['X-Project-Signature'],mac(raw))
        self.assertNotIn(KEY,repr((self.client,self.client._routes,headers,raw)))
        response.read.assert_called_once_with(65537)
        response.close.assert_called_once()
        self.conn.close.assert_called_once()

    def test_reject_unsafe_routes_without_echo(self):
        for url in ('http://example.test','https://name:password@example.test',
                    'https://@example.test','https://example.test/#fragment',
                    'https://example.test/path?key=private','https://host?','https://example.test#',
                    'https://example.test:0','https://example.test:bad','https://example.test:65536',
                    'https://example.test\n','https://example.test/a/../b',
                    'https://example.test//other','https://example.test/%2e%2e/a',
                    'https://host\\evil/path','https://[::1]evil/','https://[bad','https://host/'+KEY):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, '^Invalid project broker configuration$'):
                broker.ProjectBroker({'demo':dict(url=url,secret=KEY)})
        for item in (None, {}, {'name':'demo'}, {'wrong':KEY}, dict(self.routes['demo'],extra=True),
                     *(dict(self.routes['demo'],secret=k) for k in [None, 'x'*31, ' '*32, 'א'*40, KEY+'\n'])):
            with self.assertRaises(ValueError):
                broker.ProjectBroker({'demo':item})
        with self.assertRaises(ValueError):
            broker.ProjectBroker(dict(self.routes, another=self.routes['demo']))
        self.https.assert_not_called()

    def test_duplicate_destination_rejected_even_with_separate_secrets(self):
        for first, second in (
            ('https://example.test/demo', 'https://example.test/demo'),
            ('https://EXAMPLE.test', 'https://example.test:443/'),
            ('https://[::1]:8443/demo', 'https://[0:0:0:0:0:0:0:1]:8443/demo'),
        ):
            with self.subTest(first=first), self.assertRaisesRegex(
                    ValueError, '^Invalid project broker configuration$'):
                broker.ProjectBroker(dict(one=dict(url=first, secret=KEY),
                                          two=dict(url=second, secret='z'*32)))
        broker.ProjectBroker(dict(one=dict(url='https://example.test/a', secret=KEY),
                                  two=dict(url='https://example.test/b', secret='z'*32)))
        self.https.assert_not_called()

    def test_no_unconfigured_project_or_invalid_source(self):
        for field, invalid in [('project','unknown'),('project','https://example.test'),('project',[]),
                               ('correlation','g'*32),('correlation','a'*31),('question','  '),('question','x'*8193),
                               ('language','fr'),('question',{}),('question','\ud800'),('language',None)]:
            args = {k:REQUEST[k] for k in ('project','correlation','question','language')}
            args[field] = invalid
            with self.assertRaises(ValueError):
                self.client(**args)
        self.https.assert_not_called()

    def test_question_digest_bound_to_exact_source(self):
        question = ' ' + '🎧' * 8190 + '\n'
        digest = sha256(question.encode('utf-8')).hexdigest()
        self.response(question_sha256=digest, answer='Project scope')
        self.assertEqual(self.client('demo', REQUEST['correlation'], question, 'he'), 'Project scope')
        _, _, body, headers = self.conn.request.call_args.args
        self.assertEqual(broker.verify_request(body, headers['X-Project-Signature'], KEY),
                         dict(REQUEST,question=question))
        with self.assertRaises(RuntimeError):
            self.client('demo', REQUEST['correlation'], question.strip(), 'he')
        with self.assertRaises(RuntimeError):
            self.lookup()

    def test_companion_exact_raw_bytes_and_direction(self):
        for language in ('en','he'):
            for question in (QUESTION,'  e\u0301  ','How do tasks work?', 'A' * 8192):
                request = dict(REQUEST,language=language,question=question)
                wire = encode(request) + b'\n'
                parsed = broker.verify_request(wire,mac(wire),KEY)
                self.assertEqual(parsed,request)
                raw, sig = broker.sign_response(parsed,'first\nשני',KEY)
                self.assertEqual(sig,mac(raw,RESPONSE_DOMAIN))
                self.assertEqual(json.loads(raw),reply(request,'first\nשני'))
                self.assertNotIn('question',json.loads(raw))
                self.assertNotIn(question.encode(),raw)
                with self.assertRaises(ValueError):
                    broker.verify_request(wire[:-1],mac(wire),KEY)

    def test_companion_rejects_unknown_fields_duplicates_bad_mac_and_stale(self):
        good = encode(REQUEST)
        for sig in ('',None,mac(good,RESPONSE_DOMAIN),mac(good,key='z'*32),'א'*64):
            with self.assertRaises(ValueError):
                broker.verify_request(good,sig,KEY)
        for raw in (b'\xff', good+b' '*65536, b'[]', good[:-1]+b',"question":"duplicate"}',
                    encode(dict(REQUEST,kind='status')), encode(dict(REQUEST,question='x'*8193)), encode(dict(REQUEST,timestamp=True)),
                    encode(dict(REQUEST,nonce='x'*32)), encode(dict(REQUEST,project='Demo')),
                    encode(dict(REQUEST,timestamp=NOW-61)),encode(dict(REQUEST,timestamp=NOW+61))):
            with self.assertRaises(ValueError):
                broker.verify_request(raw,mac(raw),KEY)
        for text in ('', '   ', ' trimmed ', None, 'x'*3001,'a\0b','\ud800'):
            with self.assertRaises(ValueError):
                broker.sign_response(REQUEST,text,KEY)
        body, _ = broker.sign_response(REQUEST,'א'*3000,KEY)
        self.assertLessEqual(len(body),broker.MAX_RESPONSE_BYTES)

    def test_even_signed_replies_need_exact_fresh_final(self):
        valid = encode(reply(REQUEST,'ok'))
        for fields in [dict(state='submitted'), dict(project='other'),dict(correlation='b'*32),
                       dict(question_sha256='f'*64),dict(question=QUESTION),dict(language='en'),dict(nonce='c'*32),
                       dict(timestamp=NOW+61),dict(timestamp=NOW-61),dict(timestamp=float(NOW)),
                       dict(answer=' '),dict(answer='a'*3001),dict(answer={'text':'x'}),
                       dict(extra='private'),dict(raw=valid[:-1]+b',"answer":"bad"}'),
                       dict(raw=b'x'*65537),dict(raw=b'\xff'),dict(raw=b'[]'),dict(mime='text/html')]:
            with self.subTest(keys=list(fields)), self.assertRaises(RuntimeError):
                self.response(**fields)
                self.lookup()
        result = self.response()
        result.length += 10
        with self.assertRaises(RuntimeError):
            self.lookup()

    def test_key_is_per_project_and_response_bound_to_distinct_request_nonce(self):
        other = 'z' * 33
        self.client = broker.ProjectBroker(dict(self.routes,second=dict(url='https://example.test',secret=other)))
        first = dict(REQUEST,project='second')
        answer = encode(reply(first,'ready'))
        self.response(raw=answer)
        with self.assertRaises(RuntimeError):  # Correct reply fields, wrong project key.
            self.client('second',REQUEST['correlation'],QUESTION,'he')
        self.response(raw=answer,signature=mac(answer,RESPONSE_DOMAIN,other))
        self.assertEqual(self.client('second',REQUEST['correlation'],QUESTION,'he'),'ready')
        with patch.object(broker.secrets,'token_hex',return_value='d'*32), self.assertRaises(RuntimeError):
            self.client('second',REQUEST['correlation'],QUESTION,'he')

    def test_no_retries_redirects_or_sensitive_errors(self):
        for fields in (dict(status=302),dict(status=307),dict(status=401),dict(status=503),
                       dict(signature='f'*64),dict(signature='')):
            self.https.reset_mock()
            self.response(**fields)
            with self.assertRaisesRegex(RuntimeError,'^Project broker answer unavailable$'):
                self.lookup()
            self.https.assert_called_once()
            self.conn.request.assert_called_once()
            self.conn.close.assert_called_once()
        self.conn.request.reset_mock()
        self.conn.request.side_effect = TimeoutError(QUESTION)
        with self.assertRaisesRegex(RuntimeError,'^Project broker answer unavailable$'):
            self.lookup()
        self.conn.request.assert_called_once()


if __name__ == '__main__':
    unittest.main()
