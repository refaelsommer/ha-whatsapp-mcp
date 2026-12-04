import copy
import json
import os
import socketserver
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_container_exit import _timestamp
from cloud_container_collection import collect_stopped_bundle, ContainerCollectionError
from cloud_docker_inspection import DockerInspectionTransport


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.bundle = json.loads(CATALOG.read_text())['bundles'][-1]
        self.bindings = {}; self.containers = {}; self.images = {}; self.calls = []
        self.started = '2026-12-04T10:00:00Z'; self.finished = '2026-12-04T11:00:00Z'
        self.wall = _timestamp(self.finished)+1000
        for index, role in enumerate(COMPONENTS, 1):
            artifact = self.bundle['components'][role]
            binding = dict(container_id=str(index)*64, container_name='/fixture_'+role,
                           image_id=artifact['config_digests']['arm64'], expected_started_at=self.started)
            self.bindings[role] = binding
            self.containers[role] = dict(Id=binding['container_id'], Name=binding['container_name'],
                Image=binding['image_id'], Config={'Env':['PRIVATE=secret']}, Mounts=['private-path'],
                State=dict(Status='exited',Running=False,Paused=False,Dead=False,Restarting=False,
                    OOMKilled=False,Pid=0,ExitCode=0,Error='',StartedAt=self.started,FinishedAt=self.finished))
            self.images[role] = dict(Id=binding['image_id'],Architecture='arm64',Os='linux',Config=dict(Labels={
                'org.opencontainers.image.version':artifact['version'],
                'org.opencontainers.image.revision':artifact['revision']}))
        self.mutate = lambda role, count: None
        outer = self
        class Transport:
            def inspect_container(self, role):
                outer.calls.append(('container', role))
                outer.mutate(role, outer.calls.count(('container', role)))
                return json.dumps(outer.containers[role]).encode()
            def inspect_image(self, role):
                outer.calls.append(('image', role))
                return json.dumps(outer.images[role]).encode()
        self.transport = Transport()

    def collect(self, **kw):
        return collect_stopped_bundle(self.transport,self.bindings,platform='arm64',
            expected_bundle=kw.pop('expected_bundle', self.bundle['id']),
            wall_clock=kw.pop('wall_clock',lambda:self.wall),
            monotonic_clock=kw.pop('monotonic_clock',lambda:100),**kw)

    def test_complete_two_pass_collection_redacts_without_authority(self):
        report = self.collect()
        self.assertEqual(list(report['components']),list(COMPONENTS))
        self.assertEqual(self.calls,[(kind,role) for role in COMPONENTS for kind in ('container','image')]
                         +[('container',role) for role in COMPONENTS])
        for key in ('source_authenticated','live_barrier_verified','execution_authorized',
                    'configuration_preservation_verified'): self.assertFalse(report[key])
        for text in ('PRIVATE','secret','private-path','fixture_','Mounts','Env'):
            self.assertNotIn(text,json.dumps(report))

    def test_restart_or_state_change_on_second_pass_rejects_entire_collection(self):
        for field,value in [('Running',True),('StartedAt','2026-12-04T10:01:00Z'),
                            ('FinishedAt','2026-12-04T10:59:59Z')]:
            original = copy.deepcopy(self.containers)
            def mutate(role,count):
                if role == 'person-a' and count == 2: self.containers[role]['State'][field] = value
            self.mutate = mutate; self.calls = []
            with self.assertRaises(ContainerCollectionError): self.collect()
            self.containers = original

    def test_mixed_or_unexpected_bundle_and_private_errors_rejected(self):
        with self.assertRaises(ContainerCollectionError): self.collect(expected_bundle='foreign')
        self.images['person-b']['Config']['Labels']['org.opencontainers.image.revision']='PRIVATE'
        with self.assertRaises(ContainerCollectionError) as error: self.collect()
        self.assertNotIn('PRIVATE',str(error.exception))

    def test_invalid_binding_is_rejected_before_io(self):
        self.bindings['gateway']['expected_started_at']='invalid'
        with self.assertRaises(ContainerCollectionError): self.collect()
        self.assertEqual(self.calls,[])

    def test_deadline_and_backward_clocks_fail(self):
        for ticks in ([100,99],[100,30_000_000_101]):
            clock=iter(ticks)
            with self.assertRaises(ContainerCollectionError): self.collect(monotonic_clock=lambda:next(clock))
        wall=iter([self.wall,self.wall-1])
        with self.assertRaises(ContainerCollectionError): self.collect(wall_clock=lambda:next(wall))

    def test_later_transport_failure_returns_no_partial_report(self):
        def fail(role,count):
            if role=='gateway': raise OSError('PRIVATE socket failure')
        self.mutate=fail
        with self.assertRaises(ContainerCollectionError) as error:self.collect()
        self.assertEqual(str(error.exception),'Bound container collection unavailable or inconsistent')


    def test_real_unix_transport_and_collectors_together(self):
        outer = self
        routes = {}
        for role, binding in self.bindings.items():
            routes['/v1.47/containers/'+binding['container_id']+'/json'] = ('container', role)
            routes['/v1.47/images/'+binding['image_id']+'/json'] = ('image', role)
        requests = []
        fail_second_pass = False
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                requests.append(self.path)
                kind, role = routes[self.path]
                value = outer.containers[role] if kind == 'container' else outer.images[role]
                if fail_second_pass and kind == 'container' and requests.count(self.path) == 2:
                    value = copy.deepcopy(value)
                    value['State']['StartedAt'] = '2026-12-04T10:01:00Z'
                body = json.dumps(value).encode()
                self.send_response(200)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers(); self.wfile.write(body)
        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory).resolve()/'engine.sock')
            with Server(path, Handler) as server:
                os.chmod(path,0o600)
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    self.transport= DockerInspectionTransport(path,{role:{key:value[key]
                        for key in ('container_id','image_id')} for role,value in self.bindings.items()},
                        owner_uid=os.getuid(),api_version='v1.47',timeout=2)
                    report=self.collect()
                    self.assertEqual(report['result'],'matches_reviewed_stopped_bundle')
                    self.assertEqual(len(requests),9)
                    self.assertFalse(report['source_authenticated'])
                    self.assertNotIn('PRIVATE',json.dumps(report))
                    self.assertNotIn('fixture_',json.dumps(report))
                    requests.clear(); fail_second_pass=True
                    with self.assertRaises(ContainerCollectionError):self.collect()
                    # Six first-pass requests, then the changed first container.
                    self.assertEqual(len(requests),7)
                    self.assertEqual(len(set(requests)),6)
                finally:
                    server.shutdown();thread.join()
