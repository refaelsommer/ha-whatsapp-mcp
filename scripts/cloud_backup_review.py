"""Read exact backup coverage twice; metadata is not restore verification.

Trusted operator code supplies account/app bindings and authenticated transport.
No archive download, decryption, creation, restore, discovery or live grant.
"""
from datetime import datetime
import hashlib
import json
import math
import re
import time

from cloud_artifact_check import COMPONENTS
from cloud_rollout_journal import identifier
from supervisor_job_protocol import _data


class BackupReviewError(ValueError):
    pass


def collect_backup_review(request, backup_slug, bindings, *, location,
                          created_after, created_before, clock=time.time,
                          monotonic=time.monotonic):
    try:
        if (not identifier(backup_slug) or type(bindings) is not dict or set(bindings)!=set(COMPONENTS)
                or type(created_after) is not int or type(created_before) is not int
                or not 0<=created_after<=created_before<=253402300799): raise ValueError()
        selected='.local' if location is None else location
        if selected!='.local' and not identifier(selected): raise ValueError()
        bound={}
        for role,item in bindings.items():
            if (type(item) is not dict or set(item)!={'slug','version'} or not identifier(item['slug'])
                    or type(item['version']) is not str
                    or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}',item['version']) is None): raise ValueError()
            bound[role]=dict(item)
        if len({v['slug'] for v in bound.values()})!=3: raise ValueError()
        def number(v):return type(v) in (int,float) and math.isfinite(v) and v>=0
        started,wall_start=monotonic(),clock()
        if not number(started) or not number(wall_start): raise ValueError()
        last_tick,last_wall=started,wall_start
        def check():
            nonlocal last_tick,last_wall
            tick,wall=monotonic(),clock()
            if (not number(tick) or not number(wall) or not last_tick<=tick<=started+30
                    or not last_wall<=wall<=wall_start+30): raise ValueError()
            last_tick,last_wall=tick,wall
            return wall
        def read():
            check()
            data=_data(request('GET','/backups/'+backup_slug+'/info',None))
            check()
            if (type(data) is not dict or data.get('slug')!=backup_slug
                    or data.get('type') not in ('full','partial') or type(data.get('compressed')) is not bool
                    or type(data.get('date')) is not str): raise ValueError()
            date=datetime.fromisoformat(data['date'].replace('Z','+00:00'))
            if date.utcoffset() is None: raise ValueError()
            stamp=date.timestamp()
            if not created_after<=stamp<=min(created_before,wall_start): raise ValueError()
            locations=data.get('locations')
            if type(locations) is not list or not 0<len(locations)<=256: raise ValueError()
            normalized=['.local' if item is None else item for item in locations]
            if (any(type(item) is not str for item in normalized)
                    or len(set(normalized))!=len(normalized) or selected not in normalized): raise ValueError()
            attributes=data.get('location_attributes')
            if type(attributes) is not dict: raise ValueError()
            copy=attributes.get(selected)
            if (type(copy) is not dict or type(copy.get('protected')) is not bool
                    or type(copy.get('size_bytes')) is not int or not 0<copy['size_bytes']<2**63): raise ValueError()
            apps=data.get('addons')
            if type(apps) is not list or not 3<=len(apps)<=4096: raise ValueError()
            by_slug={}
            for app in apps:
                if type(app) is not dict or not identifier(app.get('slug')) or app['slug'] in by_slug: raise ValueError()
                by_slug[app['slug']]=app
            for item in bound.values():
                if by_slug.get(item['slug'],{}).get('version')!=item['version']: raise ValueError()
            return dict(backup=backup_slug,created_at=stamp,type=data['type'],compressed=data['compressed'],
                location=selected,protected=copy['protected'],size_bytes=copy['size_bytes'],bindings=bound)
        first=read();second=read()
        if first!=second: raise ValueError()
        digest=hashlib.sha256(b'wa-backup-metadata-v1\0'+json.dumps(second,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        return dict(result='backup_metadata_matches',observed_at=int(check()),created_at=second['created_at'],
            metadata_digest=digest,size_bytes=second['size_bytes'],protected=second['protected'],
            components={role:dict(version=item['version']) for role,item in bound.items()},
            stable_across_reads=True,source_authenticated=False,archive_integrity_verified=False,
            recovery_verified=False,execution_authorized=False)
    except Exception:
        raise BackupReviewError('Bound backup metadata unavailable or inconsistent') from None
