"""Bounded Linux child for private recovery manifests; never an MCP endpoint.

Status credentials travel only over an anonymous bounded pipe. Source hashes and
paths are private return data. No files are written; caller owns source approval.
"""
import json
import math
from pathlib import Path
import sys
from cloud_backup_worker import _exchange, MAX_WIRE
from cloud_directory_metadata import directory_facts, verify_file_parents


class RecoveryWorkerError(ValueError):
    pass


def collect_recovery_in_worker(root,account,inventory,status_binding,expected_cycle,*,root_owner,
                               max_bytes=4_000_000_000,wall_seconds=120,cpu_seconds=60,
                               memory_bytes=512*1024*1024,stop=None,socket_inventory=None):
    try:
        from cloud_account_observation import ROLES,_decode,_hex,_token
        if (sys.platform!='linux' or account not in ROLES or not _hex(expected_cycle,64)
                or type(inventory) is not dict or not 0<len(inventory)<=256
                or type(status_binding) is not dict or set(status_binding)!={'path','token','owner_uid'}
                or type(status_binding['path']) is not str or not _token(status_binding['token'])
                or type(status_binding['owner_uid']) is not int or not 0<=status_binding['owner_uid']<=2147483647
                or type(root_owner) is not int or root_owner<0
                or type(max_bytes) is not int or not 0<max_bytes<=2**40
                or type(wall_seconds) not in (int,float) or not math.isfinite(wall_seconds) or not 0<wall_seconds<=300
                or type(cpu_seconds) is not int or not 1<=cpu_seconds<=300
                or type(memory_bytes) is not int or not 128*1024*1024<=memory_bytes<=1024**3):raise ValueError()
        request=dict(root=str(root),account=account,inventory=inventory,status_binding=status_binding,
            expected_cycle=expected_cycle,root_owner=root_owner,max_bytes=max_bytes,timeout=wall_seconds,socket_inventory=socket_inventory)
        payload=json.dumps(dict(request=request,cpu_seconds=cpu_seconds,memory_bytes=memory_bytes),
                           allow_nan=False,separators=(',',':')).encode()
        # Freeze caller-owned dictionaries before child execution or callbacks.
        frozen=_decode(payload)['request']
        raw=_exchange([sys.executable,'-E','-s','-B',str(Path(__file__).resolve()),'--worker'],payload,wall_seconds,stop=stop)
        report=_decode(raw)
        if (type(report) is not dict or set(report)!={'account','required_files','required_directories','stable_across_reads',
                'regular_file_coverage_verified','inventory_complete','recovery_verified','execution_authorized'} or report['account']!=account
                or report['regular_file_coverage_verified'] is not (frozen['socket_inventory'] is not None)
                or report['stable_across_reads'] is not True
                or any(report[k] is not False for k in ('inventory_complete','recovery_verified','execution_authorized'))
                or type(report['required_files']) is not dict
                or set(report['required_files'])!={'data/'+name for name in frozen['inventory']}):raise ValueError()
        if frozen['socket_inventory'] is not None:
            directories=directory_facts(report['required_directories'])
            verify_file_parents(report['required_files'],directories)
        elif report['required_directories'] is not None:raise ValueError()
        total=0
        for path,fact in report['required_files'].items():
            if type(fact) is not dict:raise ValueError()
            if fact=={'absent':True}:
                if set(fact)!={'absent'} or fact['absent'] is not True or frozen['inventory'][path[5:]]['optional'] is not True:raise ValueError()
            else:
                if (set(fact)!={'size','sha256'} or type(fact['size']) is not int
                        or not 0<=fact['size']<=max_bytes or not _hex(fact['sha256'],64)):raise ValueError()
                total+=fact['size']
        if total>max_bytes:raise ValueError()
        return report
    except Exception:
        raise RecoveryWorkerError('Private recovery worker unavailable or exceeded limits') from None


def _worker():
    try:
        import resource
        if sys.platform!='linux':raise ValueError()
        resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))
        resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3));resource.setrlimit(resource.RLIMIT_CPU,(300,300))
        raw=sys.stdin.buffer.read(MAX_WIRE+1)
        if len(raw)>MAX_WIRE:raise ValueError()
        from cloud_account_observation import _decode
        value=_decode(raw);cpu,memory=value['cpu_seconds'],value['memory_bytes']
        if type(cpu) is not int or not 1<=cpu<=300 or type(memory) is not int or not 128*1024*1024<=memory<=1024**3:raise ValueError()
        resource.setrlimit(resource.RLIMIT_AS,(memory,memory));resource.setrlimit(resource.RLIMIT_CPU,(cpu,cpu))
        from cloud_maintenance_status import MaintenanceStatusClient
        from cloud_recovery_manifest import collect_recovery_files
        request=value['request'];binding=request.pop('status_binding')
        request['status']=MaintenanceStatusClient(binding['path'],request['account'],binding['token'],owner_uid=binding['owner_uid'])
        result=collect_recovery_files(**request)
        output=json.dumps(result,allow_nan=False,separators=(',',':')).encode()
        if len(output)>MAX_WIRE:raise ValueError()
        sys.stdout.buffer.write(output);sys.stdout.buffer.flush();return 0
    except BaseException:return 1


if __name__=='__main__':raise SystemExit(_worker() if sys.argv[1:]==['--worker'] else 1)
