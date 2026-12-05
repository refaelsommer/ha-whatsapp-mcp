"""Native account files -> real TLS -> host composition, synthetic state only."""
import json
import os
from pathlib import Path
import ssl
import socket
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from cloud_account_observation import AccountObservationRPC,AccountObservationClient,AccountObservationError
from cloud_account_state_reader import AccountStateReader
from cloud_artifact_check import COMPONENTS
from cloud_maintenance_gate import MaintenanceGate
from cloud_observation_server import ObservationServer
from cloud_observation_transport import ObservationTransport
from cloud_protected_inventory import FEATURES,observation_profile
from cloud_remote_preservation import RemotePreservationCollector,RemotePreservationError
from cloud_observation_clients import initialize_clients_from_services,open_preservation_collector
from cloud_observation_provision import initialize_observation
from supervisor_preservation import BOOL_FIELDS,NULLABLE_FIELDS


def main():
    assert sys.platform=='linux' and os.geteuid()==0,'Native fixture requires Linux root'
    tls=Path(os.environ['WA_TEST_TLS_DIRECTORY'])
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(tls/'cert.pem',tls/'key.pem')
    ca=(tls/'cert.pem').read_text()
    bindings={r:dict(slug='fixture_'+r.replace('-','_'),repository='fixture_repo') for r in COMPONENTS}
    servers=[];gates=[];clients={};options={};reads={r:0 for r in COMPONENTS};host_calls=[]
    mode=[None];service_roots={};expected_urls={};tokens={};preservation_keys={}
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        try:
            for i,role in enumerate(COMPONENTS):
                data=root/role;data.mkdir(mode=0o700)
                options[role]=data/'options.json'
                options[role].write_text('{"synthetic_secret":"never-return"}')
                options[role].chmod(0o600)
                gate=MaintenanceGate(root/(role+'-gate'),role,initialize=True);gates.append(gate)
                features={} if role=='gateway' else dict.fromkeys(FEATURES,False)
                with socket.socket() as reservation:
                    reservation.bind(('127.0.0.1',0));port=reservation.getsockname()[1]
                initialize_observation(data,role,bind_host='127.0.0.1',bind_port=port,
                    certificate=(tls/'cert.pem').read_bytes(),private_key=(tls/'key.pem').read_bytes())
                config=json.loads((data/'cloud-observation/service.json').read_text())
                tokens[role]=config['token']
                preservation_keys[role]=(data/'cloud-observation/preservation.key').read_bytes()
                service_roots[role]=data
                expected_urls[role]='https://127.0.0.1:'+str(port)+ObservationTransport.PATH
                reader=AccountStateReader(role,data,features,'a'*64,preservation_keys[role],gate,root_owner=0)
                def read(reader=reader,role=role):
                    reads[role]+=1
                    return reader()
                token=tokens[role]
                rpc=AccountObservationRPC(role,reader.profile_digest,token,read)
                server=ObservationServer('127.0.0.1',port,context,rpc);server.start();servers.append(server)
                transport=ObservationTransport('https://127.0.0.1:'+str(server.address[1])+ObservationTransport.PATH,ca)
                clients[role]=AccountObservationClient(role,reader.profile_digest,token,transport)
            def request(method,path,payload):
                assert method=='GET' and payload is None
                role=next(r for r in COMPONENTS if path=='/addons/'+bindings[r]['slug']+'/info')
                host_calls.append(role)
                info=dict(**bindings[role],options={'synthetic_secret':'host-never-return'},
                    **{k:False for k in BOOL_FIELDS},**{k:None for k in NULLABLE_FIELDS},boot='auto',network={})
                if mode[0]=='drift' and len(host_calls)==4:
                    options[role].write_text('{"synthetic_secret":"changed-during-collection"}')
                if mode[0]=='wrong_host':info['repository']='foreign'
                return json.dumps(dict(result='ok',data=info)).encode()
            client_root=root/'operator-observation'
            initialize_clients_from_services(client_root,service_roots,expected_urls)
            collector=open_preservation_collector(client_root,request,bindings,{r:c.profile_digest for r,c in clients.items()})
            assert not host_calls and not any(reads.values())
            first=collector()
            assert host_calls==list(COMPONENTS)*2 and all(v==2 for v in reads.values())
            assert first['stable_across_reads'] is True
            assert all(first[k] is False for k in ('source_authenticated','snapshot_complete','maintenance_barrier_verified','execution_authorized'))
            assert 'never-return' not in json.dumps(first)
            assert all(token not in json.dumps(first) for token in tokens.values())
            assert len(set(tokens.values()))==3 and len(set(preservation_keys.values()))==3
            # Change only the authenticated artifact binding. Config material
            # must stay equal, but clients retaining the old profile must fail.
            for i,role in enumerate(COMPONENTS):
                old=clients[role];port=servers[i].address[1];servers[i].close()
                features={} if role=='gateway' else dict.fromkeys(FEATURES,False)
                upgraded=AccountStateReader(role,root/role,features,'b'*64,preservation_keys[role],gates[i],root_owner=0)
                expected=observation_profile(role,features,'b'*64,root_owner=0,traversable_directories=False)['profile_digest']
                assert upgraded.profile_digest==expected and expected!=old.profile_digest
                def read(reader=upgraded,role=role):
                    reads[role]+=1
                    return reader()
                token=tokens[role]
                server=ObservationServer('127.0.0.1',port,context,
                    AccountObservationRPC(role,upgraded.profile_digest,token,read))
                server.start();servers[i]=server
                try:old.observe()
                except AccountObservationError:pass
                else:raise AssertionError('Old artifact profile accepted after replacement')
                clients[role]=AccountObservationClient(role,expected,token,
                    ObservationTransport('https://127.0.0.1:'+str(port)+ObservationTransport.PATH,ca))
            collector=open_preservation_collector(client_root,request,bindings,{r:c.profile_digest for r,c in clients.items()})
            assert collector()['components']==first['components'],'Artifact-only change caused configuration drift'
            options['person-a'].write_text('{"synthetic_secret":"changed-once"}')
            second=collector()
            assert first['components']['person-a']!=second['components']['person-a']
            assert all(first['components'][r]==second['components'][r] for r in ('person-b','gateway'))
            before=dict(reads);mode[0]='wrong_host'
            try:collector()
            except RemotePreservationError:pass
            else:raise AssertionError('Wrong host identity accepted')
            assert reads==before
            mode[0]='drift';host_calls.clear()
            try:collector()
            except RemotePreservationError:pass
            else:raise AssertionError('File drift accepted')
            mode[0]=None
            wrong=AccountObservationClient('person-a',clients['person-a'].profile_digest,tokens['person-a'],
                ObservationTransport('https://127.0.0.1:'+str(servers[1].address[1])+ObservationTransport.PATH,ca))
            swapped=dict(clients,**{'person-a':wrong});before=dict(reads)
            try:RemotePreservationCollector(request,bindings,swapped,b'z'*32)()
            except RemotePreservationError:pass
            else:raise AssertionError('Foreign account endpoint accepted')
            assert reads==before
            print('Real account files/gates through TLS and host composition: all three roles, provisioned service-to-operator bindings, artifact-independent preservation, stale-profile denial, drift, isolation and redaction PASS')
        finally:
            for server in reversed(servers):server.close()
            for gate in reversed(gates):gate.close()


if __name__=='__main__':main()
