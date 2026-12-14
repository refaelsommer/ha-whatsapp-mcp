"""One private, isolated, group-approved Codex thread per WSGI process.

Serve behind a private HTTPS reverse proxy with request logging disabled.
Never point at a personal workspace. Only fixed questions reach this thread.
"""
from contextlib import closing
import json
import os
import pwd
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Lock
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'whatsapp_mcp'))
from project_broker import MAX_REQUEST_BYTES, SIGNATURE_HEADER, verify_request, sign_response
from config_json import unique_fields

MAX_EVENTS_BYTES = 256 * 1024
CLI_TIMEOUT = 35
TOPICS = {
    'status': 'Latest ordinary software change and tests. Distinguish a lookup from a code change.',
    'fields': 'Dashboard public schema field names, types and descriptions only. No record values.',
    'overview': 'Give the latest software change and tests, public dashboard field names and types only, '
                'then the group-approved HTTPS dashboard URL alone on the last line. No data values.',
    'link': 'Return only the documented group-approved HTTPS dashboard URL without credentials or query.',
}


def require(condition):
    if not condition:
        raise ValueError('Project request unavailable')


class Relay:
    def __init__(self, *, project, thread, workspace, executable, secret, journal, links):
        self.project, self.secret = project, secret
        self.workspace = Path(workspace).resolve(strict=True)
        self.executable = Path(executable).resolve(strict=True)
        self.thread = str(uuid.UUID(thread))
        self.journal = Path(journal)
        require(self.workspace.is_dir() and self.executable.is_file())
        require(self.journal.is_absolute() and not self.journal.is_symlink())
        require(not self.journal.resolve().is_relative_to(self.workspace))
        require(type(links) is list and all(re.fullmatch(r'https://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9_./-]*', x) for x in links))
        self.links = frozenset(links)
        self.lock = Lock()
        with closing(sqlite3.connect(self.journal)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS claimed (ref TEXT PRIMARY KEY, nonce TEXT UNIQUE NOT NULL)')
        self.journal.chmod(0o600)

    def run(self, prompt):
        # One command, no shell or member text. Dedicated account with an empty tool configuration.
        cmd = [str(self.executable), 'exec', '--sandbox', 'read-only', '--ignore-user-config',
               'resume', '--json', self.thread, '-']
        # The CLI runs as the dedicated workspace owner, never as the broker.
        user = pwd.getpwuid(self.workspace.stat().st_uid)
        require(user.pw_uid not in (0, os.geteuid()))
        env = dict(HOME=user.pw_dir, USER=user.pw_name, PATH='/usr/bin:/bin', LANG='C.UTF-8')
        with TemporaryFile() as stream:
            with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=stream,
                                  stderr=subprocess.DEVNULL, cwd=self.workspace,
                                  start_new_session=True, env=env, user=user.pw_uid,
                                  group=user.pw_gid, extra_groups=[]) as process:
                try:
                    process.communicate(prompt.encode(), timeout=CLI_TIMEOUT)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    raise ValueError('Project reply timed out') from None
                require(process.returncode == 0 and stream.tell() <= MAX_EVENTS_BYTES)
            stream.seek(0)
            return [json.loads(line, object_pairs_hook=unique_fields) for line in stream]

    def dispatch(self, request):
        ref, kind = request['correlation'], request['kind']
        require(request['project'] == self.project and (kind not in ('link','overview') or self.links))
        require(self.lock.acquire(blocking=False))
        try:
            with closing(sqlite3.connect(self.journal)) as db, db:
                db.execute('INSERT INTO claimed VALUES (?,?)', (ref, request['nonce']))
            label = 'PROJECT-' + ref
            language = {'en':'English', 'he':'Hebrew'}[request['language']]
            prompt = (f'One short {language} answer for the approved project group. '
                      f'Begin with {label} on a line by itself. {TOPICS[kind]} '
                      'Use only group-approved software facts. Do not use tools, send messages, '
                      'or include private or operational information. If unsure, output only UNAVAILABLE.')
            events = self.run(prompt)
            require(events[0]['type'] == 'thread.started' and events[0]['thread_id'] == self.thread)
            require(events[-1]['type'] == 'turn.completed')
            require(events[1]['type'] == 'turn.started')
            answers = []
            for event in events[2:-1]:
                require(event['type'] in ('item.started', 'item.completed'))
                item = event['item']
                require(item['type'] in ('agent_message', 'reasoning'))
                if event['type'] == 'item.completed' and item['type'] == 'agent_message':
                    require(item.get('phase','final_answer') == 'final_answer')
                    answers.append(item['text'])
            require(len(answers) == 1 and answers[0].startswith(label + '\n'))
            answer = answers[0][len(label)+1:].strip()
            require(answer and answer != 'UNAVAILABLE' and label not in answer)
            if kind == 'link':
                require(answer in self.links)
            else:
                body = answer
                if kind == 'overview':
                    body, _, link = answer.rpartition('\n')
                    require(body.strip() and body.strip() != 'UNAVAILABLE' and link in self.links)
                require('://' not in body and 'www.' not in body.lower())
            return answer
        finally:
            self.lock.release()

    def __call__(self, env, start):
        headers = [('Content-Type','application/json'), ('Cache-Control','no-store')]
        try:
            require(env['REQUEST_METHOD'] == 'POST' and not env.get('QUERY_STRING'))
            require(env['CONTENT_TYPE'] == 'application/json')
            size = int(env['CONTENT_LENGTH'])
            require(0 < size <= MAX_REQUEST_BYTES)
            body = env['wsgi.input'].read(size)
            require(len(body) == size)
            request = verify_request(body, env['HTTP_X_PROJECT_SIGNATURE'], self.secret)
            raw, signature = sign_response(request, self.dispatch(request), self.secret)
        except Exception:
            start('403 Forbidden', headers)
            return [b'{}']
        start('200 OK', headers + [(SIGNATURE_HEADER, signature)])
        return [raw]


def create_app():
    """WSGI factory. Store only the private config path in the service environment."""
    path = Path(os.environ['PROJECT_RELAY_CONFIG'])
    require(not path.is_symlink() and path.is_file() and not path.stat().st_mode & 0o077)
    config = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_fields)
    workspace = Path(config['workspace']).resolve(strict=True)
    require(not path.resolve().is_relative_to(workspace))
    require(path.stat().st_uid == os.geteuid() and workspace.stat().st_uid not in (0, os.geteuid()))
    return Relay(**config)
