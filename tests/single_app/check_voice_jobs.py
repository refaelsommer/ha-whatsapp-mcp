"""Offline checks for long-running transcription, lease renewal and paging."""
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import voice_service as service
import voice_window as window


class PreparationNotices(unittest.TestCase):
    def test_slow_edits_do_not_block_each_bucket(self):
        clock = [100.]
        sent = []
        def notify(percent, **fields):
            sent.append((fields['stage'], percent))
            clock[0] += 4
        check = Mock()
        notice = service.PreparationNotices(check, notify)
        with patch.object(service, 'monotonic', side_effect=lambda: clock[0]):
            for phase, first in [('download', 0), ('split', 1)]:
                for n in range(first, 21):
                    notice(service.MeasuredProgress(phase, n, 20))
        self.assertEqual(sent, [('download', 0), ('download', 5), ('download', 100),
                                ('split', 5), ('split', 100)])
        self.assertEqual(check.call_count, 41)

    def test_slow_work_updates_and_revocation_during_suppression(self):
        notify, check = Mock(), Mock()
        notice = service.PreparationNotices(check, notify)
        with patch.object(service, 'monotonic', return_value=1) as now:
            notice(service.MeasuredProgress('split', 1, 20))
            now.return_value += service.PREPARATION_EDIT_INTERVAL_SECONDS
            notice(service.MeasuredProgress('split', 2, 20))
            check.side_effect = RuntimeError('revoked')
            with self.assertRaisesRegex(RuntimeError, 'revoked'):
                notice(service.MeasuredProgress('split', 3, 20))
        self.assertEqual(notify.call_count, 2)
        self.assertEqual(check.call_count, 3)


class VoiceJobs(unittest.TestCase):
    def test_staged_reports_keep_separate_sources_after_final_read(self):
        jobs = service.VoiceJobs()
        worker = object()
        def get(source,part=0,offset=0):
            return jobs.read('a',worker,source,lambda _: (b'a'*99000,b'b'),
                             part=part,byte_offset=offset,staged=True)
        def report(source,part,value,action='recognized'):
            return jobs.report('a',worker,source,part,value['part_sha256'],action)
        first = get('one')
        with self.assertRaisesRegex(Exception,'REPORT_INVALID'):
            report('one',0,first)
        end = get('one',offset=first['next_byte_offset'])
        report('one',0,end)
        self.assertEqual(jobs.current['a']['idle_deadline'],jobs.reports['a','one'].expires)
        last = get('one',1)
        other = get('two')
        self.assertEqual(report('one',1,last),('recognition',100,2,2,0))
        self.assertEqual(report('two',0,other,'stopped'),('stop',None,2,0,0))
        self.assertEqual(report('one',1,last,'translating'),('translate',None,2,2,0))
        self.assertFalse(jobs.current)

    def test_same_event_poll_and_paging(self):
        jobs = service.VoiceJobs()
        worker = object()
        release = Event()
        self.addCleanup(release.set)
        text = 'ab' * service.PAGE_CHARS + 'c'
        def recognize(progress):
            progress(25)
            release.wait(5)
            return dict(transcript=text)
        compute = Mock(side_effect=recognize)
        def call(offset=0, source='owner'):
            return jobs.read('ref', worker, source, compute, offset)
        with patch.object(service,'WAIT_SECONDS',0.05):
            pending = call()
            self.assertEqual(pending['state'],'processing')
            self.assertEqual(pending['retry_after_seconds'],10)
            self.assertEqual(call()['progress_percent'],25)
            with self.assertRaisesRegex(Exception,'TRANSCRIPTION_BUSY'):
                call(source='other')
        release.set()
        first = call()
        with self.assertRaisesRegex(Exception,'OFFSET_INVALID'):
            call(1)
        second = call(first['next_offset'])
        last = call(second['next_offset'])
        self.assertEqual(first['transcript'] + second['transcript'] + last['transcript'], text)
        self.assertNotIn('next_offset',last)
        self.assertFalse(jobs.current)
        with self.assertRaisesRegex(Exception,'PAGE_EXPIRED'):
            call(second['next_offset'])
        compute.assert_called_once()

    def test_preserve_only_admitted_sources_until_deadline(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        window.install(db)
        db.executescript("""
            CREATE TABLE invocation_event_refs(ref,account,generation,chat,message_id,kind,source_time,observed);
            INSERT INTO invocation_event_refs VALUES ('a',1,1,1,1,1,1,1),('b',1,1,2,1,1,1,1);
            CREATE TABLE invocation_sources AS SELECT account,generation,chat,message_id,kind,source_time,observed
                FROM invocation_event_refs;
            INSERT INTO voice_windows VALUES ('action','a',3600);
        """)
        window.prune_sources(db,2000)
        self.assertEqual(db.execute('SELECT chat FROM invocation_sources').fetchall(),[(1,)])
        self.assertEqual(db.execute('SELECT ref FROM invocation_event_refs').fetchall(),[('a',)])
        window.prune_sources(db,3600)
        for table in ('invocation_sources','invocation_event_refs','voice_windows'):
            self.assertFalse(db.execute('SELECT * FROM '+table).fetchall())


if __name__ == '__main__':
    unittest.main()
