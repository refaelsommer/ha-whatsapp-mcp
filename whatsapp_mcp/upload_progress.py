"""Account-qualified upload acknowledgements for an existing private Drive job."""
from contextlib import closing
import json

from cloud_catalog import AccountEndpoint
from drive_jobs import JOB_SCHEMA_PATTERN, MAX_UPLOAD_BYTES, valid_job


NAME = 'drive_report_upload'
TOOL = {'name': NAME, 'description': 'Record the cumulative byte offset acknowledged by Google for this account and Drive job. Retrying an older offset is safe. Returns the saved upload offset and the observed HA media and Drive states. Stop uploading if HA reports a terminal media state.',
        'inputSchema': {'type': 'object', 'additionalProperties': False,
                        'required': ['job', 'acknowledged_bytes'], 'properties': {
                            'job': {'type': 'string', 'pattern': JOB_SCHEMA_PATTERN},
                            'acknowledged_bytes': {'type': 'integer', 'minimum': 0, 'maximum': MAX_UPLOAD_BYTES}}}}


class UploadProgress:
    def __init__(self, accounts):
        self.accounts = accounts
        with closing(accounts.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS upload_acknowledgements '
                       '(account TEXT, generation TEXT, job TEXT, received INTEGER NOT NULL, '
                       'PRIMARY KEY(account,generation,job))')

    def bind(self, endpoint):
        if 'drive_status' not in endpoint.allowed_tools:
            raise ValueError('Upload reporting requires scoped Drive status')
        def discover():
            tools = endpoint.list_tools()
            return [*tools, TOOL] if any(t['name'] == 'drive_status' for t in tools) else tools

        def call(name, args):
            if name == 'drive_status':
                generation = self.accounts.generation(endpoint.ref)
                response = endpoint.call_tool(name, args)
                if response.get('isError') or not generation:
                    return response
                status = response.get('structuredContent') or {}
                size = status.get('declared_bytes')
                job = args.get('job')
                if status.get('job') != job or type(size) is not int or size <= 0:
                    return response
                with closing(self.accounts.connect()) as db:
                    row = db.execute(
                        'SELECT u.received FROM upload_acknowledgements u JOIN accounts a '
                        'ON a.ref=u.account AND a.request_key=u.generation '
                        'WHERE u.account=? AND u.generation=? AND u.job=? '
                        'AND NOT EXISTS (SELECT 1 FROM deleting d WHERE d.ref=a.ref)',
                        (endpoint.ref, generation, job)).fetchone()
                if row is None:
                    return response
                enriched = dict(status, acknowledged_bytes=row[0], upload_percent=row[0]*100//size)
                return {**response, 'structuredContent': enriched,
                        'content': [{'type':'text','text':json.dumps(enriched)}]}
            if name != NAME:
                return endpoint.call_tool(name, args)
            if set(args) != {'job','acknowledged_bytes'}:
                raise ValueError('Invalid upload report')
            job, received = args['job'], args['acknowledged_bytes']
            if (not valid_job(job)
                    or type(received) is not int or not 0 <= received <= MAX_UPLOAD_BYTES):
                raise ValueError('Invalid upload report')
            generation = self.accounts.generation(endpoint.ref)
            if not generation:
                raise ValueError('Account unavailable')
            result = endpoint.call_tool('drive_status', {'job': job})
            status = result.get('structuredContent') or {}
            size = status.get('declared_bytes')
            if (result.get('isError') or status.get('job') != job or type(size) is not int
                    or not 0 < size <= MAX_UPLOAD_BYTES or received > size):
                raise ValueError('Upload report denied')
            with closing(self.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute('SELECT request_key FROM accounts WHERE ref=? AND ref NOT IN '
                                     '(SELECT ref FROM deleting)',(endpoint.ref,)).fetchone()
                if current != (generation,):
                    raise ValueError('Account changed')
                key = (endpoint.ref,generation,job)
                db.execute('INSERT INTO upload_acknowledgements VALUES (?,?,?,?) '
                           'ON CONFLICT(account,generation,job) DO UPDATE SET received=max(received,excluded.received)',
                           (*key,received))
                saved, = db.execute('SELECT received FROM upload_acknowledgements WHERE '
                                    'account=? AND generation=? AND job=?',key).fetchone()
            value = dict(job=job, acknowledged_bytes=saved, upload_percent=saved*100//size)
            for field in ('media_state', 'drive_state'):
                if isinstance(status.get(field), str):
                    value[field] = status[field]
            return {'structuredContent':value, 'content':[{'type':'text','text':json.dumps(value)}]}
        return AccountEndpoint(endpoint.ref, endpoint.allowed_tools, discover, call)
