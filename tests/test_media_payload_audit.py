import importlib.util
from pathlib import Path
import tempfile
import os
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('audit', Path(__file__).parents[1]/'scripts/audit_media_payloads.py')
audit_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_module)


class PayloadAuditTests(unittest.TestCase):
    def test_named_and_deleted_open_payloads_and_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root/'data/cloud-media'; media.mkdir(parents=True)
            (media/'media.json').write_text('SECRET CONFIG MUST NOT APPEAR')
            (media/'ledger').mkdir(); (media/'ledger/media.sqlite3').write_bytes(b'metadata')
            (root/'tmp').mkdir()
            (root/'data/store/media-tmp').mkdir(parents=True)
            proxy = root/'proxy'; proxy.mkdir()
            proc = root/'proc'; fd = proc/'123/fd'; fd.mkdir(parents=True)
            clean = audit_module.audit(root, proc, ['/proxy'])
            self.assertEqual(clean['result'], 'clean')
            payload = root/'tmp/wa-media-secret-private-name'; payload.write_bytes(b'payload')
            report = audit_module.audit(root, proc, ['/proxy'])
            self.assertEqual(report['named_payloads'], 1)
            self.assertEqual(report['result'], 'payload_present')
            payload.unlink()
            # /proc symlinks retain deleted descriptor names. A second symlink
            # models the still-readable descriptor without accessing payload bytes.
            target = media/'temporary (deleted)'; target.write_bytes(b'open')
            (fd/'9').symlink_to(target)
            report = audit_module.audit(root, proc, ['/proxy'])
            self.assertEqual(report['open_payload_descriptors'], 1)
            self.assertEqual(report['result'], 'payload_present')
            self.assertNotIn('secret', str(report).lower())

    def test_only_exact_metadata_paths_are_excluded_and_archive_configuration_is_retained(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for relative in ('data/cloud-media/ledger','tmp','data/store/media-tmp','proxy','proc/123/fd'):
                (root/relative).mkdir(parents=True)
            media=root/'data/cloud-media'
            for name in ('media.json','archive.json','supervisor.lock','ledger/owner.lock','ledger/media.sqlite3',
                         'ledger/media.sqlite3-wal','ledger/media.sqlite3-shm','ledger/media.sqlite3-journal'):
                (media/name).write_bytes(b'private retained metadata')
            self.assertEqual(audit_module.audit(root,root/'proc',['/proxy'])['result'],'clean')
            extra=media/'ledger/unexpected-payload';extra.write_bytes(b'fixture')
            report=audit_module.audit(root,root/'proc',['/proxy'])
            self.assertEqual(report['result'],'payload_present');self.assertEqual(report['named_payloads'],1)
            self.assertEqual(report['payload_bytes'],7)
            self.assertNotIn('unexpected-payload',str(report));self.assertNotIn('private retained',str(report))
            extra.unlink();(media/'archive.json').unlink();(media/'archive.json').symlink_to(media/'media.json')
            self.assertEqual(audit_module.audit(root,root/'proc',['/proxy'])['result'],'inconclusive')

    def test_reserved_socket_names_require_sockets_not_payload_files(self):
        import socket
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for relative in ('data/cloud-media','tmp','data/store/media-tmp','proxy','proc/123/fd'):
                (root/relative).mkdir(parents=True)
            endpoint=root/'data/cloud-media/archive.sock'
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
                server.bind(str(endpoint))
                self.assertEqual(audit_module.audit(root,root/'proc',['/proxy'])['result'],'clean')
            endpoint.unlink();endpoint.write_bytes(b'not a socket')
            self.assertEqual(audit_module.audit(root,root/'proc',['/proxy'])['result'],'inconclusive')

    def test_one_payload_with_multiple_handles_counts_bytes_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'data/cloud-media').mkdir(parents=True)
            (root/'tmp').mkdir()
            (root/'data/store/media-tmp').mkdir(parents=True)
            (root/'proxy').mkdir()
            fd = root/'proc/123/fd'; fd.mkdir(parents=True)
            payload = root/'tmp/wa-media-fixture'
            payload.write_bytes(b'1234567')
            (fd/'7').symlink_to(payload)
            (fd/'8').symlink_to(payload)
            report = audit_module.audit(root, root/'proc', ['/proxy'])
            self.assertEqual(report['named_payloads'], 1)
            self.assertEqual(report['open_payload_descriptors'], 2)
            self.assertEqual(report['unique_payload_files'], 1)
            self.assertEqual(report['payload_bytes'], 7)
            self.assertEqual(report['result'], 'payload_present')

    def test_shared_app_actual_worker_and_coordinator_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root/'data/account-config/person-a/cloud-media'
            temp = root/'data/workers/person-a/media-tmp'
            for path in (media, temp, root/'tmp', root/'proxy', root/'proc/123/fd'):
                path.mkdir(parents=True)
            (media/'drive.json').write_text('{}')
            (media/'drive-jobs.sqlite').touch()
            def inspect():
                return audit_module.audit(root, root/'proc', ['/proxy'], account='person-a')
            self.assertEqual(inspect()['result'], 'clean')
            (media/'body').write_bytes(b'abc')
            (temp/'wa-upload-fixture').write_bytes(b'ab')
            self.assertEqual(inspect()['payload_bytes'], 5)
            self.assertEqual(inspect()['named_payloads'], 2)
            self.assertEqual(audit_module.audit(root, root/'proc', ['/proxy'], account='person-b')['result'], 'inconclusive')

    def test_missing_inspection_surfaces_are_not_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            report = audit_module.audit(Path(directory), Path(directory)/'missing', [])
            self.assertEqual(report['result'], 'inconclusive')

    def test_account_tmpdir_payload_and_open_descriptor_are_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in ['data/cloud-media', 'tmp', 'data/store/media-tmp', 'proxy', 'proc/123/fd']:
                (root/relative).mkdir(parents=True)
            payload = root/'data/store/media-tmp/wa-upload-fixture'
            payload.write_bytes(b'private fixture')
            (root/'proc/123/fd/8').symlink_to(payload)
            report = audit_module.audit(root, root/'proc', ['/proxy'])
            self.assertEqual(report['result'], 'payload_present')
            self.assertEqual(report['named_payloads'], 1)
            self.assertEqual(report['open_payload_descriptors'], 1)
            self.assertEqual(report['payload_bytes'], 15)
            (root/'proc/123/fd/8').unlink()
            payload.unlink()
            self.assertEqual(audit_module.audit(root, root/'proc', ['/proxy'])['result'], 'clean')
            (root/'data/store/media-tmp').rmdir()
            self.assertEqual(audit_module.audit(root, root/'proc', ['/proxy'])['result'], 'inconclusive')


    def test_nested_deleted_handles_match_recursive_named_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for relative in ('data/cloud-media','tmp','data/store/media-tmp','proxy','proc/123/fd'):
                (root/relative).mkdir(parents=True)
            backing=root/'private-backing';backing.write_bytes(b'1234567')
            fd=root/'proc/123/fd/7';fd.symlink_to(backing)
            for target in ('data/cloud-media/job/payload', 'tmp/wa-media-job/payload',
                           'data/store/media-tmp/wa-upload-job/payload'):
                with patch.object(audit_module.os,'readlink',return_value=str(root/target)+' (deleted)'):
                    report=audit_module.audit(root,root/'proc',['/proxy'])
                self.assertEqual(report['named_payloads'],0)
                self.assertEqual(report['open_payload_descriptors'],1)
                self.assertEqual(report['payload_bytes'],7)
                self.assertEqual(report['result'],'payload_present')
                self.assertNotIn('private',str(report))

    def test_symlinked_inspection_roots_are_inconclusive(self):
        for redirected in ('data/cloud-media','tmp','data/store/media-tmp','proxy'):
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                for relative in ('data/cloud-media','tmp','data/store/media-tmp','proxy','proc/123/fd'):
                    (root/relative).mkdir(parents=True)
                empty=root/'alternate';empty.mkdir()
                path=root/redirected;path.rmdir();path.symlink_to(empty,target_is_directory=True)
                report=audit_module.audit(root,root/'proc',['/proxy'])
                self.assertEqual(report['result'],'inconclusive')
                self.assertGreater(report['inspection_errors'],0)


    @unittest.skipUnless(sys.platform == 'linux' and Path('/proc/self/fd').is_dir(),
                         'Requires real Linux proc descriptor semantics')
    def test_linux_unlinked_payload_lifecycle_and_duplicate_handles(self):
        for account in ('person-a','person-b'):
            with tempfile.TemporaryDirectory(prefix=account+'-audit-') as directory:
                root=Path(directory).resolve()
                for relative in ('data/cloud-media','tmp','data/store/media-tmp','proxy','proc/123'):
                    (root/relative).mkdir(parents=True)
                # Restrict this fixture's process inventory to the current real
                # process. readlink/stat still operate on actual kernel handles.
                (root/'proc/123/fd').symlink_to('/proc/self/fd',target_is_directory=True)
                self.assertEqual(audit_module.audit(root,root/'proc',['/proxy'])['result'],'clean')
                for relative in ('data/cloud-media','data/cloud-media/nested','data/cloud-media/ledger',
                                 'tmp/wa-media-job','data/store/media-tmp/wa-upload-job'):
                    storage=root/relative;storage.mkdir(exist_ok=True)
                    with tempfile.TemporaryFile(mode='w+b',dir=storage) as payload:
                        payload.write(b'fixture-bytes');payload.flush()
                        self.assertTrue(os.readlink('/proc/self/fd/'+str(payload.fileno())).endswith(' (deleted)'))
                        self.assertEqual(list(storage.iterdir()),[])
                        duplicate=os.dup(payload.fileno())
                        try:
                            report=audit_module.audit(root,root/'proc',['/proxy'])
                            self.assertEqual(report['result'],'payload_present')
                            self.assertEqual(report['named_payloads'],0)
                            self.assertEqual(report['open_payload_descriptors'],2)
                            self.assertEqual(report['unique_payload_files'],1)
                            self.assertEqual(report['payload_bytes'],13)
                            self.assertNotIn(str(root),str(report))
                        finally:os.close(duplicate)
                        report=audit_module.audit(root,root/'proc',['/proxy'])
                        self.assertEqual(report['open_payload_descriptors'],1)
                    report=audit_module.audit(root,root/'proc',['/proxy'])
                    self.assertEqual(report['result'],'clean')
                    self.assertEqual(report['payload_bytes'],0)
                    self.assertEqual(report['open_payload_descriptors'],0)
                    if relative!='data/cloud-media':storage.rmdir()


    def test_existing_process_without_fd_surface_is_inconclusive(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for relative in ('data/cloud-media','tmp','data/store/media-tmp','proxy','proc/123'):
                (root/relative).mkdir(parents=True)
            report=audit_module.audit(root,root/'proc',['/proxy'])
            self.assertEqual(report['result'],'inconclusive')
            self.assertEqual(report['processes_inspected'],0)
            self.assertEqual(report['processes_disappeared'],0)
            self.assertGreater(report['inspection_errors'],0)

    def test_closed_descriptor_race_is_reported_without_claiming_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for relative in ('data/cloud-media','tmp','data/store/media-tmp','proxy','proc/123/fd'):
                (root/relative).mkdir(parents=True)
            (root/'proc/123/fd/9').symlink_to(root/'already-gone')
            with patch.object(audit_module.os,'readlink',side_effect=FileNotFoundError):
                report=audit_module.audit(root,root/'proc',['/proxy'])
            self.assertEqual(report['processes_inspected'],1)
            self.assertEqual(report['descriptors_disappeared'],1)
            self.assertEqual(report['payload_bytes'],0)
            self.assertEqual(report['result'],'clean')
