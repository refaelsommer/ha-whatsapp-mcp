"""Bounded direct A-to-B delivery acceptance, using existing authorized adapters.

Trusted operator library, not an MCP tool or an authorization source. No default
connections or grants. It proves neither owner-authored invocation nor Dot cloud
execution; bot-prefixed probes deliberately avoid invocation loops.
"""
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'whatsapp_mcp_gateway'))
from read_policy import Binding, ReadGateway, utc
from write_policy import WriteBinding, WriteGateway


class DirectDeliveryProbe:
    def __init__(self, ledger, write_binding, read_binding, *, sender_self_jid,
                 receiver_self_jid, clock=None, sleep=time.sleep):
        grant, scope = write_binding.grant, read_binding.scope
        if (grant.account_id == scope.account_id
                or {grant.account_id, scope.account_id} != {'person-a', 'person-b'}
                or grant.canonical_jid != receiver_self_jid
                or scope.canonical_jid != sender_self_jid
                or not re.fullmatch(r'[0-9]+@(s\.whatsapp\.net|lid)', sender_self_jid)
                or not re.fullmatch(r'[0-9]+@(s\.whatsapp\.net|lid)', receiver_self_jid)
                or sender_self_jid == receiver_self_jid
                or not re.fullmatch(r'🤖 Cloud direct probe [a-f0-9]{32}', grant.text)
                or not grant.enabled or not scope.enabled
                or utc(scope.since) > utc(grant.starts_at)
                or utc(scope.until) < utc(grant.expires_at)
                or utc(scope.expires_at) < utc(grant.expires_at)):
            raise ValueError('Probe requires exact account, marker and observation bindings')
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.sleep, self.grant, self.scope = sleep, grant, scope
        self.writer = WriteGateway(ledger, [write_binding], clock=self.clock)
        self.reader = ReadGateway([read_binding], clock=self.clock)

    def run(self, request_key, *, observations=12):
        if type(observations) is not int or not 1 <= observations <= 12:
            raise ValueError('Invalid observation bound')
        report = dict(result='not_started', send_job=None, receipt=None,
                      observations=0, direct_delivery_observed=False,
                      owner_invocation_verified=False, slack_wake_verified=False,
                      dot_cloud_execution_verified=False, reply_verified=False)
        if not utc(self.grant.starts_at) <= self.clock() < utc(self.grant.expires_at):
            report['result'] = 'outside_approved_window'
            return report
        try:
            job = self.writer.call(self.grant.account_id, 'approved_text_send',
                                   dict(approval_id=self.grant.approval_id, idempotency_key=request_key))
            report['send_job'] = job['job_id']
            sent = self.writer.execute(self.grant.account_id, job['job_id'])
        except Exception:
            # The durable send ledger is authoritative after an ambiguous error.
            report['result'] = 'send_status_requires_review'
            return report
        if sent['state'] != 'succeeded':
            report['result'] = sent['state']
            return report
        report['receipt'] = sent['message_id']
        for index in range(observations):
            if self.clock() >= utc(self.grant.expires_at):
                report['result'] = 'observation_expired'
                return report
            try:
                result = self.reader.call(self.scope.account_id, 'approved_chat_messages',
                    dict(chat_ref=self.scope.chat_ref, since=self.scope.since,
                         until=self.scope.until, limit=20))
            except Exception:
                report['result'] = 'observation_unavailable'
                return report
            report['observations'] += 1
            if self.clock() >= utc(self.grant.expires_at):
                report['result'] = 'observation_expired'
                return report
            if result['truncated']:
                report['result'] = 'observation_incomplete'
                return report
            matches = [msg for msg in result['messages'] if msg['text'] == self.grant.text]
            if len(matches) > 1:
                report['result'] = 'duplicate_marker_observed'
                return report
            if matches:
                msg = matches[0]
                if (msg['id'] != sent['message_id'] or msg['from_me'] is not False
                        or not utc(self.grant.starts_at) <= utc(msg['timestamp']) < utc(self.grant.expires_at)):
                    report['result'] = 'receipt_or_direction_mismatch'
                    return report
                report.update(result='direct_delivery_observed', direct_delivery_observed=True)
                return report
            if index + 1 < observations:
                self.sleep(1)
        report['result'] = 'receipt_not_observed'
        return report


def main():
    import argparse
    import json
    import sqlite3
    from cloud_readiness import unique_pairs
    from read_policy import ReadScope
    from write_policy import WriteGrant
    from send_ledger import SendLedger
    from upstream import ReadTransport, WriteTransport

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger-directory', required=True,
                        help='Private persistent directory; reuse it for all retries of this probe')
    args = parser.parse_args()
    ledger = None
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError('oversized probe configuration')
        config = json.loads(raw, object_pairs_hook=unique_pairs)
        fields = {'write_grant', 'read_scope', 'sender_self_jid', 'receiver_self_jid',
                  'sender_connection', 'receiver_connection', 'request_key'}
        if type(config) is not dict or set(config) != fields:
            raise ValueError('invalid probe configuration')
        for field in ('sender_connection', 'receiver_connection'):
            if type(config[field]) is not dict or set(config[field]) != {'url', 'token', 'ca_pem'}:
                raise ValueError('invalid connection')
        # Existing bounded HTTPS adapters: IP SAN, certificate verification,
        # closed tool sets, bounded bodies/deadlines, no redirects or retries.
        writer = WriteTransport(**config['sender_connection'])
        reader = ReadTransport(**config['receiver_connection'])
        grant, scope = WriteGrant(**config['write_grant']), ReadScope(**config['read_scope'])
        ledger = SendLedger(args.ledger_directory)
        probe = DirectDeliveryProbe(ledger, WriteBinding(grant, writer), Binding(scope, reader),
                                    sender_self_jid=config['sender_self_jid'],
                                    receiver_self_jid=config['receiver_self_jid'])
        report = probe.run(config['request_key'])
        print(json.dumps(report, sort_keys=True))
        return 0 if report['direct_delivery_observed'] else 2
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, RecursionError):
        print('{"result":"probe_unavailable","direct_delivery_observed":false,"dot_cloud_execution_verified":false}')
        return 2
    finally:
        if ledger is not None:
            ledger.close()


if __name__ == '__main__':
    raise SystemExit(main())
