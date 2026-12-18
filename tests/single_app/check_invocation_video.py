"""Run the hosted owner route with synthetic archive and worker metadata only."""
from contextlib import closing
from unittest import TestCase, main
from unittest.mock import patch
import json

import check_hosted_catalog as hosted


class InvocationVideo(TestCase):
    setUp = hosted.HostedCatalog.setUp

    def start(self, origin, *, prompt='Assistant, transcribe this video', owner=True):
        ref = 'person-a'
        self.jid = hosted.CHAT[ref]
        self.archive = db = self.archives[ref]
        self.video = 'clip' if origin == 'quote' else 'source'
        self.row = dict(id='source', from_me=owner, text=prompt, chat_jid=self.jid)
        if origin == 'quote':
            self.row.update(reply_to='clip')
            db.execute("INSERT INTO messages VALUES(0,?,'clip','',?,0,0,0,0,NULL,0,'video')",
                       (self.jid,self.now-1))
        else:
            self.row.update(media_type='video')
        if origin == 'reaction':
            with closing(self.accounts.connect()) as account, account:
                for table in ('invocation_event_refs','invocation_sources'):
                    account.execute(f"UPDATE {table} SET kind='reaction' WHERE account=?", (ref,))
        db.execute("UPDATE messages SET text=?,from_me=?,media_type=? WHERE message_id='source'",
                   (prompt,int(owner),self.row.get('media_type','')))
        original = hosted.NativeScopedClient.request
        def transport(client, method, params):
            if params.get('name') == 'message_context':
                target = params['arguments']['message_id']
                row = self.row if target == 'source' else dict(
                    chat_jid=self.jid, id='clip', from_me=False, media_type='video', text='Assistant transcribe')
                value = dict(chat_jid=self.jid, target_index=0, messages=[row.copy()])
                return dict(structuredContent=value, content=[dict(type='text', text=json.dumps(value))])
            return original(client, method, params)
        self.enterContext(patch.object(hosted.NativeScopedClient,'request',transport))
        def invoke(name, /, **args):
            result = self.runtime.call_tool(name, args)
            if name == 'person_a__invocation_start':
                self.result = result
                return result.get('structuredContent', {})
            self.assertFalse(result.get('isError'),name)
            return result.get('structuredContent', {})
        self.invoke = invoke
        if not owner:
            # Verified owner reaction may target another sender, but a new request cannot.
            with self.assertRaisesRegex(ValueError,'Unverified invocation'):
                hosted.HostedCatalog.start_fixture_reply(self)
            return
        fields = hosted.HostedCatalog.start_fixture_reply(self)
        self.fence = {key:fields[key] for key in ('epoch','chat_jid','message_id','executor_token')}
        self.fence['event_ref'] = self.events[ref]
        return self.result['structuredContent']

    def get(self, action, **fields):
        return self.runtime.call_tool('person_a__get_invocation_audio',
                                      dict(self.fence, progress_action=action, **fields))

    def positive(self, origin, **options):
        start = self.start(origin, **options)
        if origin == 'caption':
            self.assertEqual(start['source_media_type'],'video')
            self.assertNotIn('source_video_id',start)
        else:
            field = 'target_message' if origin == 'reaction' else 'reply_to'
            self.assertEqual(start[field]['media_type'],'video')
        with patch('voice_audio.prepare',return_value=(b'fake_audio',)) as prepare, \
             patch('voice_transcription.transcribe_stream',side_effect=AssertionError('HA ASR')):
            self.assertEqual(self.get('preflight')['structuredContent'],dict(state='preflight',notice_confirmed=True))
            prepare.assert_not_called()
            page = self.get('read')['structuredContent']
            self.assertEqual(page['mime_type'],'audio/ogg')
            self.assertEqual(prepare.call_args.args[1:], (self.jid,self.video))
            self.assertTrue(prepare.call_args.kwargs['video'])
            part = dict(part=0,part_sha256=page['part_sha256'])
            self.assertEqual(self.get('verify', **part)['structuredContent']['state'],'authorized')
            self.assertEqual(self.get('recognized', **part)['structuredContent']['completed'],1)
            self.assertEqual(prepare.call_count,1)

    def test_quote(self):
        self.positive('quote')

    def test_quoted_lesson_summary(self):
        self.positive('quote', prompt='Assistant, תסכם לי בקצרה בעברית את השיעור')

    def test_quoted_video_summary(self):
        self.positive('quote', prompt='Assistant, please summarize this video')

    def test_summary_cannot_select_direct_caption(self):
        self.start('caption', prompt='Assistant, summarize this')
        self.assertTrue(self.get('read')['isError'])

    def test_summary_cannot_change_quote(self):
        self.start('quote', prompt='Assistant, סכם בבקשה')
        self.row['reply_to'] = 'other'
        with patch('voice_audio.prepare') as prepare:
            self.assertEqual(self.get('read')['structuredContent']['error_code'], 'AUDIO_SOURCE_UNAVAILABLE')
            prepare.assert_not_called()

    def test_caption(self):
        self.positive('caption')

    def test_reaction(self):
        self.positive('reaction')

    def test_not_owner(self):
        self.start('caption',owner=False)

    def test_unrelated_caption(self):
        start = self.start('caption',prompt='Assistant, what is in this video?')
        self.assertNotIn('source_media_type',start)
        self.assertTrue(self.get('read')['isError'])

    def test_unrelated_quote_ignores_embedded_command(self):
        self.start('quote',prompt='Assistant, describe the room')
        self.assertTrue(self.get('preflight')['isError'])

    def test_changed_caption(self):
        self.start('caption')
        self.row['text'] = 'Assistant unrelated'
        self.assertTrue(self.get('read')['isError'])


if __name__ == '__main__':
    main()
