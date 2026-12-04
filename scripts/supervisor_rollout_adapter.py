"""Supervisor wire-protocol adapter with explicitly injected authenticated I/O.

No token loading, default transport, CLI, app permission changes or MCP exposure.
The observation/preflight providers must verify live artifacts, preservation,
recovery and quiescence; ordinary Supervisor app metadata is insufficient.
"""
from cloud_rollout_journal import RolloutError
from supervisor_job_protocol import submission_receipt, job_status


class SupervisorRolloutAdapter:
    def __init__(self, journal, request, observe, preflight):
        self.journal, self.request = journal, request
        self.observe_provider, self.preflight_provider = observe, preflight
        self.roles = {value['slug']:role for role,value in journal.spec['bindings'].items()}

    def _role(self, slug):
        if type(slug) is not str or slug not in self.roles:
            raise RolloutError('Unbound Supervisor component')
        return self.roles[slug]

    def observe(self, slug):
        self._role(slug)
        return self.observe_provider(slug)

    def preflight(self, slug, recovery_reference):
        self._role(slug)
        return self.preflight_provider(slug,recovery_reference)

    def submit(self, slug, action):
        role = self._role(slug)
        row = next(row for row in self.journal.status()['components'] if row['role']==role)
        step = next(step for step in self.journal.spec['steps'] if step['component']==role)
        if row['state'] != 'claimed' or action not in ('install','update') or action != step['proposed_action']:
            raise RolloutError('Supervisor operation not claimed')
        payload = {'background':True}
        if action == 'update': payload['backup']=False  # Separate verified recovery point is required.
        raw = self.request('POST','/store/addons/'+slug+'/'+action,payload)
        return submission_receipt(raw)

    def poll(self, job_id):
        rows = [row for row in self.journal.status()['components'] if row['job']==job_id and row['state']=='waiting']
        if len(rows)!=1: raise RolloutError('Unknown Supervisor operation')
        slug = self.journal.spec['bindings'][rows[0]['role']]['slug']
        raw = self.request('GET','/jobs/'+job_id,None)
        return job_status(raw,job_id,slug)
