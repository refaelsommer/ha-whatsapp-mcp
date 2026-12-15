"""Production hosted responder catalog for the configured Grok connection."""
from copy import deepcopy
import json
import sqlite3

import audio_transfer
import voice_outcome
import voice_audio
from assignments import PREFIX, RESPONDER
from member_contract import TOOL_NAMES
from responder_context import grok_request


class GrokRuntime:
    """Use Dot's live catalog and dispatcher under Grok's own bearer."""

    def __init__(self, catalog, member=None):
        self.catalog = catalog
        self.member = member

    def list_tools(self):
        sync = getattr(self.catalog,'context_sync',None)
        managed = getattr(getattr(sync,'service',None),'managed_return',False)
        entries = [deepcopy(t) for t in self.catalog.list_tools() if voice_outcome.allowed(t['name'], False) and (managed or t['name']!='context_db_search')]
        if sync and sync.service and 'grok' not in sync.service.managed:
            from context_sync import BACKUP_START
            entries.append(deepcopy(BACKUP_START))
            if getattr(sync.service,'grok_mcp_readback',False):
                from context_sync import GROK_RESTORE, GROK_READY
                entries = [entry for entry in entries if entry['name']!=GROK_RESTORE['name']]
                entries.extend(deepcopy([GROK_RESTORE,GROK_READY]))
        if audio_transfer.supports_probe(self.catalog):
            entries.extend(deepcopy([audio_transfer.PROBE,voice_audio.CHECK]))
        for entry in entries:
            if entry['name'] in ('person_a__invocation_finish','person_b__invocation_finish'):
                from scoped_invocation import TOOLS
                entry['inputSchema']['properties']['text'] = deepcopy(TOOLS[1]['inputSchema']['properties']['text'])
            if entry['name'].endswith('__invocation_start'):
                entry['description'] += ' A newly accepted start returns verified source_text and, when available under account-wide read access, source_group_name for the invoking group. When checkpoint and checkpoint_revision are returned, use this account-and-chat snapshot for finish or cancel. Release with the same executor and the responder definition key.'
        return entries + (self.member.list_tools() if self.member else [])

    def call_tool(self, name, args):
        if not voice_outcome.allowed(name, False):
            raise ValueError('Invalid tool name')
        if name == voice_audio.CHECK['name'] and audio_transfer.supports_probe(self.catalog):
            return voice_audio.sample(args)
        if name == audio_transfer.PROBE['name'] and audio_transfer.supports_probe(self.catalog):
            return audio_transfer.probe(args)
        if self.member and name in TOOL_NAMES:
            return self.member.call_tool(name,args)
        is_start = name.endswith('__invocation_start')
        with grok_request(source=is_start):
            if name=='context_db_grok_ready':
                sync = getattr(self.catalog,'context_sync',None)
                if not getattr(getattr(sync,'service',None),'grok_mcp_readback',False):
                    raise ValueError('Grok MCP readback disabled')
                value = sync.call(name,args)
                return dict(structuredContent=value,content=[dict(type='text',text=json.dumps(value))])
            if name=='context_db_backup_start':
                sync = getattr(self.catalog,'context_sync',None)
                if not sync:
                    raise ValueError('Backup unavailable')
                value = sync.backup_start(args)
                return dict(structuredContent=value,content=[dict(type='text',text=json.dumps(value))])
            reply = self.catalog.call_tool(name, args)
            value = reply.get('structuredContent', {})
            if is_start and 'timings' in value and not reply.get('isError'):
                service = getattr(getattr(self.catalog,'context_sync',None),'service',None)
                if getattr(service,'managed_return',False):
                    service.attach_owner_context(self.catalog,name,value)
                    reply = dict(reply,content=[{'type':'text','text':json.dumps(value)}])
            if is_start and 'accepted_at_ms' in value and self.catalog.library:
                try:
                    metadata = self.catalog.library.call('automation_revision', {'key': PREFIX + RESPONDER})
                except (ValueError,sqlite3.Error):
                    return reply
                value = dict(value, responder_rules=metadata['structuredContent'])
                return dict(reply,structuredContent=value,content=[{'type':'text','text':json.dumps(value)}])
            return reply
