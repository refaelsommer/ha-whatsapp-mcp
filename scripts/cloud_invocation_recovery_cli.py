"""Offline invocation recovery for an explicitly stopped account runtime.

No network, initialization, release or process management. Opening existing
journals performs their normal restart classification and additive migrations.
The caller must first verify all account participants stopped and review evidence.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'candidates'))
from invocation_queue import InvocationQueue
from cloud_maintenance_gate import MaintenanceGate
from cloud_invocation_recovery import inspect_invocation_recovery,reconcile_invocation,resume_invocation_review


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError()
        result[key]=value
    return result


def _review_input(stream,*,runtime=False):
    raw=stream.read(2049)
    if len(raw)>2048:raise ValueError()
    value=json.loads(raw,object_pairs_hook=_unique)
    required=({'work_id','expected_snapshot','evidence_digest'} if runtime else
        {'work_id','batch_id','outcome','maintenance_snapshot','queue_snapshot','evidence_digest','recorded'})
    if type(value) is not dict or set(value)!=required or (not runtime and type(value['recorded']) is not bool):raise ValueError()
    return value


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account',required=True,choices=('person-a','person-b'))
    parser.add_argument('--gate-directory',required=True)
    parser.add_argument('--queue-directory',help='Required for invocation operations; omitted for ledger-only operations')
    parser.add_argument('--offline-reviewed',action='store_true',required=True,
        help='Assert all account participants stopped and recovery evidence reviewed; this does not establish approval')
    actions=parser.add_subparsers(dest='action',required=True)
    inspect=actions.add_parser('inspect');inspect.add_argument('--limit',type=int,default=20);inspect.add_argument('--after')
    ledger=actions.add_parser('inspect-ledger');ledger.add_argument('--limit',type=int,default=20);ledger.add_argument('--after')
    supervision=actions.add_parser('inspect-supervision');supervision.add_argument('--limit',type=int,default=20);supervision.add_argument('--after')
    actions.add_parser('review',help='Read one exact reviewed request JSON from stdin')
    actions.add_parser('review-runtime',help='Review a stopped runtime only; no invocation journal is opened')
    resume=actions.add_parser('resume');resume.add_argument('request_id')
    saved=actions.add_parser('saved');saved.add_argument('batch_id');saved.add_argument('--limit',type=int,default=20);saved.add_argument('--after')
    args=parser.parse_args(argv)
    gate=queue=None
    try:
        # Reject malformed review input before opening/migrating either journal.
        runtime=args.action=='review-runtime'
        ledger_only=args.action in ('review-runtime','inspect-ledger','inspect-supervision')
        if (ledger_only and args.queue_directory) or (not ledger_only and not args.queue_directory):raise ValueError()
        request=_review_input(sys.stdin.buffer,runtime=runtime) if args.action in ('review','review-runtime') else None
        gate=MaintenanceGate(args.gate_directory,args.account)
        if not ledger_only:queue=InvocationQueue(args.queue_directory,args.account)
        if runtime:result=gate.reconcile_supervision(**request)
        elif args.action=='inspect-supervision':result=gate.supervision_work(limit=args.limit,after=args.after)
        elif args.action=='inspect-ledger':result=dict(gate.unknown_work(limit=args.limit,after=args.after),observation_only=True)
        elif args.action=='inspect':
            result=inspect_invocation_recovery(gate,queue,limit=args.limit,after=args.after)
        elif args.action=='review':result=reconcile_invocation(gate,queue,**request)
        elif args.action=='resume':result=resume_invocation_review(gate,queue,args.request_id)
        else:
            result=dict(account=args.account,observation_only=True,execution_authorized=False,
                **queue.saved_recovery_requests(args.batch_id,limit=args.limit,after=args.after))
        print(json.dumps(result,sort_keys=True))
        return 0
    except Exception:
        # Never echo private paths, credentials, request contents or SQL errors.
        print('{"error":"Offline recovery unavailable; preserve journals and review state", "execution_authorized":false}')
        return 2
    finally:
        if queue is not None:queue.close()
        if gate is not None:gate.close()


if __name__=='__main__':raise SystemExit(main())
