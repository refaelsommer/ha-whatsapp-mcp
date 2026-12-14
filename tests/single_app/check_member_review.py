"""Exercise the local policy review transport without chat traffic or an external model."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sys
from threading import Thread
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from member_review import FIELDS, QUESTION_FIELDS, MemberReview


class Reply(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.request = self.path,json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(self.server.status)
        payload = json.dumps(self.server.result).encode()
        self.send_header('Content-Length', str(len(payload) + getattr(self.server, 'missing_bytes', 0)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self,*args):
        pass


class ReviewTests(unittest.TestCase):
    def test_requires_complete_affirmative_verdict_from_configured_service(self):
        with ThreadingHTTPServer(('127.0.0.1',0),Reply) as server:
            thread = Thread(target=server.serve_forever,daemon=True)
            thread.start()
            self.addCleanup(thread.join,2)
            try:
                review = MemberReview(dict(host='127.0.0.1',port=server.server_port,model='fixture'))
                policy = dict(allowed_topics='Announcements',member_rules=['Public release dates only'])
                def check():
                    return review(policy,'מתי הגרסה יוצאת?','The release is tomorrow')
                server.status = 200
                verdict = dict.fromkeys(FIELDS,True)
                reply = dict(role='assistant',content=json.dumps(verdict))
                server.result = dict(done=True,done_reason='stop',message=reply)
                self.assertTrue(check())
                path,body = server.request
                self.assertEqual(path,'/api/chat')
                self.assertNotIn('tools',body)
                self.assertEqual([m['role'] for m in body['messages']],['system','user'])
                self.assertIn('Public release dates only',body['messages'][0]['content'])
                self.assertNotIn('The release is tomorrow',body['messages'][0]['content'])
                self.assertFalse(review.approve_question(policy,'מתי הגרסה יוצאת?'))
                questions = dict.fromkeys(QUESTION_FIELDS,True)
                reply['content'] = json.dumps(questions)
                self.assertTrue(review.approve_question(policy,'מתי הגרסה יוצאת?'))
                self.assertFalse(check())
                for field in QUESTION_FIELDS:
                    reply['content'] = json.dumps(dict(questions, **{field:False}))
                    self.assertFalse(review.approve_question(policy,'מתי הגרסה יוצאת?'))
                for field in FIELDS:
                    reply['content'] = json.dumps(dict(verdict,**{field:False}))
                    self.assertFalse(check(),field)
                for value in (dict(private_data_safe=True),dict.fromkeys(FIELDS,1),['allow'],None):
                    reply['content'] = json.dumps(value)
                    self.assertFalse(check())
                reply['content'] = json.dumps(verdict)
                server.missing_bytes = 5
                self.assertFalse(check(), 'an interrupted response cannot approve a reply')
                server.missing_bytes = 0
                reply['content'] = json.dumps(verdict).replace('{', '{"private_data_safe": false, ', 1)
                self.assertFalse(check(), 'a conflicting review field cannot approve a reply')
                reply['content'] = json.dumps(verdict)
                server.result['done_reason'] = 'length'
                self.assertFalse(check())
                server.status = 503
                self.assertFalse(check())
                server.request = None
                self.assertFalse(review(policy,'x'*16000,'Answer'))
                self.assertIsNone(server.request)
            finally:
                server.shutdown()

    def test_rejects_public_endpoint_and_cloud_model(self):
        for host,model in [('8.8.8.8','local'),('0.0.0.0','local'),('127.0.0.1','example:cloud')]:
            with self.assertRaises(ValueError):
                MemberReview(dict(host=host,port=11434,model=model))


if __name__=='__main__':
    unittest.main()
