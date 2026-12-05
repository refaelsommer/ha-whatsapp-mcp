import unittest
from unittest.mock import Mock

import test_cloud_resume_intent as fixtures
from cloud_resume_dispatch import ResumeDispatch


class ResumeDispatchTests(unittest.TestCase):
    setUp=fixtures.ResumeIntentTests.setUp
    open=fixtures.ResumeIntentTests.open
    prepare=fixtures.ResumeIntentTests.prepare

    def configured(self):
        approval,consent,intents=self.prepare();consent.record(approval,actor_id='admin')
        def preflight(value):
            return dict({key:getattr(value,key) for key in ('account','plan_fingerprint','profile_digest',
                'runtime_id','maintenance_id','evidence_digest')},observed_at=self.now[0],
                held_state_verified=True,preservation_verified=True)
        def send(body):
            return dict({key:value for key,value in body.items() if key!='operation'},protocol=1,
                phase='reserved',workers_started=False,cloud_acceptance_verified=False)
        check=Mock(side_effect=preflight);request=Mock(side_effect=send)
        return approval,consent,intents,check,request,ResumeDispatch(intents,check,request)

    def test_commit_precedes_one_send_and_retry_never_calls_providers(self):
        approval,_,intents,check,request,dispatcher=self.configured()
        original=request.side_effect
        def send(body):
            self.assertEqual(intents.status(approval)['phase'],'claimed')
            self.assertEqual(body['operation'],'resume')
            return original(body)
        request.side_effect=send
        result=dispatcher.dispatch(approval)
        self.assertEqual(result['phase'],'reserved');self.assertFalse(result['execution_started'])
        self.assertEqual(result,dispatcher.dispatch(approval))
        self.assertEqual(request.call_count,1);self.assertEqual(check.call_count,2)

    def test_stale_preflight_never_claims_or_sends(self):
        approval,_,intents,check,request,dispatcher=self.configured()
        original=check.side_effect
        check.side_effect=lambda a:dict(original(a),observed_at=999)
        with self.assertRaises(ValueError):dispatcher.dispatch(approval)
        self.assertIsNone(intents.status(approval)['request_id']);request.assert_not_called()

    def test_revocation_after_commit_retains_unknown_without_send(self):
        approval,consent,intents,check,request,dispatcher=self.configured()
        original=check.side_effect
        def preflight(a):
            if intents.status(a)['request_id'] is not None:consent.revoke(a.approval_id,actor_id='admin')
            return original(a)
        check.side_effect=preflight
        self.assertEqual(dispatcher.dispatch(approval)['phase'],'unknown')
        request.assert_not_called();self.assertFalse(dispatcher.dispatch(approval)['fresh_claim'])

    def test_lost_or_foreign_receipt_retains_unknown_and_never_replays(self):
        approval,_,intents,_,request,dispatcher=self.configured()
        request.side_effect=TimeoutError('synthetic timeout after acceptance')
        self.assertEqual(dispatcher.dispatch(approval)['phase'],'unknown')
        dispatcher.dispatch(approval);self.assertEqual(request.call_count,1)

    def test_mismatched_receipt_cannot_report_reservation(self):
        approval,_,intents,_,request,dispatcher=self.configured()
        original=request.side_effect
        request.side_effect=lambda body:dict(original(body),account='person-b')
        self.assertEqual(dispatcher.dispatch(approval)['phase'],'unknown')
        self.assertEqual(intents.status(approval)['phase'],'unknown')

    def test_transport_cannot_redefine_expected_receipt_by_mutating_request(self):
        approval,_,intents,_,request,dispatcher=self.configured()
        original=request.side_effect
        def mutate(body):
            body.update(account='person-b',runtime_id='e'*64,nonce='f'*32)
            return original(body)
        request.side_effect=mutate
        self.assertEqual(dispatcher.dispatch(approval)['phase'],'unknown')
        self.assertEqual(intents.status(approval)['phase'],'unknown')
        dispatcher.dispatch(approval);self.assertEqual(request.call_count,1)

    def test_expiry_immediately_before_transport_retains_claim_without_send(self):
        approval,_,intents,check,request,_=self.configured()
        calls=[0]
        def monotonic():
            calls[0]+=1
            if calls[0]==5:self.now[0]=1500
            return 100.0
        dispatcher=ResumeDispatch(intents,check,request,monotonic=monotonic)
        self.assertEqual(dispatcher.dispatch(approval)['phase'],'unknown')
        request.assert_not_called()

    def test_composed_parent_handler_checks_committed_intent_before_reservation(self):
        import json
        from cloud_parent_resume import ParentResumeRequests
        approval,consent,intents,check,_,_=self.configured()
        reserve=Mock(return_value=None)
        target=lambda:dict(account=approval.account,profile_digest=approval.profile_digest,
            runtime_id=approval.runtime_id,maintenance_id=approval.maintenance_id,phase='held')
        def authorize(document):
            current=intents.status(approval)
            return (consent.is_active(approval) and current['phase']=='claimed'
                and current['request_id']==document['request_id'])
        parent=ParentResumeRequests(approval.account,approval.profile_digest,approval.runtime_id,
            't'*32,'o'*32,target,authorize,reserve)
        transport=Mock(side_effect=lambda body:parent.call('t'*32,json.dumps(body).encode()))
        dispatcher=ResumeDispatch(intents,check,transport)
        result=dispatcher.dispatch(approval)
        self.assertEqual(result['phase'],'reserved')
        self.assertEqual(dispatcher.dispatch(approval),result)
        reserve.assert_called_once_with(approval.maintenance_id,approval.evidence_digest)
        transport.assert_called_once()

    def test_parent_authorization_reader_completes_on_callback_thread_while_dispatch_locked(self):
        import json
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from cloud_parent_resume import ParentResumeRequests
        from cloud_resume_reader import ResumeConsentReader
        approval,_,intents,check,_,_=self.configured()
        reader=ResumeConsentReader((Path(self.temp.name)/'journal').resolve(),approval,clock=lambda:self.now[0])
        reserve=Mock(return_value=None)
        target=lambda:dict(account=approval.account,profile_digest=approval.profile_digest,
            runtime_id=approval.runtime_id,maintenance_id=approval.maintenance_id,phase='held')
        with ThreadPoolExecutor(max_workers=1) as pool:
            parent=ParentResumeRequests(approval.account,approval.profile_digest,approval.runtime_id,
                't'*32,'o'*32,target,lambda request:pool.submit(reader,request).result(timeout=2),reserve)
            dispatcher=ResumeDispatch(intents,check,lambda body:parent.call('t'*32,json.dumps(body).encode()))
            self.assertEqual(dispatcher.dispatch(approval)['phase'],'reserved')
        reserve.assert_called_once()

    def test_reconcile_lost_parent_reply_after_revocation_queries_without_reserving(self):
        import json
        from cloud_parent_resume import ParentResumeRequests
        approval,consent,intents,check,_,_=self.configured()
        reserve=Mock(return_value=None);authorize=Mock(return_value=True)
        target=lambda:dict(account=approval.account,profile_digest=approval.profile_digest,
            runtime_id=approval.runtime_id,maintenance_id=approval.maintenance_id,phase='held')
        parent=ParentResumeRequests(approval.account,approval.profile_digest,approval.runtime_id,
            't'*32,'o'*32,target,authorize,reserve)
        operations=[]
        def exchange(body):
            operations.append(body['operation'])
            result=parent.call('t'*32,json.dumps(body).encode())
            if body['operation']=='resume':raise TimeoutError('Synthetic lost reply')
            return result
        dispatcher=ResumeDispatch(intents,check,exchange)
        original=dispatcher.dispatch(approval)
        self.assertEqual(original['phase'],'unknown')
        # Reconstruct the operator while preserving the same parent boot receipt.
        from cloud_resume_consent import ResumeConsent
        from cloud_resume_intent import ResumeIntents
        self.journal.close();self.open()
        consent=ResumeConsent(self.journal,clock=lambda:self.now[0])
        intents=ResumeIntents(self.journal,consent)
        dispatcher=ResumeDispatch(intents,check,exchange)
        consent.revoke(approval.approval_id,actor_id='admin');self.now[0]=2000
        result=dispatcher.reconcile(approval)
        self.assertEqual(result['phase'],'reserved');self.assertFalse(result['execution_started'])
        self.assertEqual(result['request_id'],original['request_id'])
        self.assertEqual(dispatcher.reconcile(approval),result)
        self.assertEqual(dispatcher.dispatch(approval),result)
        self.assertEqual(operations,['resume','status']);reserve.assert_called_once();authorize.assert_called_once()
        self.assertEqual(check.call_count,2)

    def test_reconcile_missing_intent_does_not_call_any_provider(self):
        approval,_,_,check,request,dispatcher=self.configured()
        self.assertIsNone(dispatcher.reconcile(approval)['request_id'])
        check.assert_not_called();request.assert_not_called()

    def test_invalid_or_unknown_status_retains_uncertainty_without_replay(self):
        approval,_,intents,check,request,dispatcher=self.configured()
        valid=request.side_effect
        request.side_effect=TimeoutError('Synthetic loss')
        original=dispatcher.dispatch(approval)
        for mode in ('foreign','mutated','unknown','timeout'):
            with self.subTest(mode=mode):
                def reply(body):
                    self.assertEqual(body['operation'],'status')
                    self.assertEqual(body['request_id'],original['request_id'])
                    if mode=='timeout':raise TimeoutError()
                    if mode=='mutated':body['nonce']='f'*32
                    result=valid(body)
                    if mode=='foreign':result['runtime_id']='e'*64
                    if mode=='unknown':result['phase']='unknown'
                    return result
                request.side_effect=reply
                self.assertEqual(dispatcher.reconcile(approval),original)
        self.assertEqual(request.call_count,5);self.assertEqual(check.call_count,2)
        self.assertEqual(intents.status(approval),original)
