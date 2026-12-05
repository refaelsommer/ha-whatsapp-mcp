"""Build a self-contained namespaced operator code bundle; never install it."""
import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
PACKAGE='whatsapp_cloud_operator'


def build():
    sources={}
    for directory in (ROOT/'scripts',ROOT/'candidates/setup-admin'):
        for path in directory.glob('*.py'):
            if path.stem in sources:raise ValueError('Ambiguous local module')
            sources[path.stem]=path
    # Reachable through maintenance provisioning; keep this local dependency
    # namespaced instead of relying on an unrelated HA-installed module.
    sources['invocation_queue']=ROOT/'candidates/invocation_queue.py'
    trees={};raw={};external=set();pending=['cloud_resume_transport','cloud_resume_authorization','cloud_resume_reader','cloud_parent_resume','cloud_resume_dispatch','cloud_resume_intent','cloud_resume_consent','provision_cloud_maintenance','provision_cloud_setup','install_cloud_integration','provision_cloud_review','cloud_frontend_assets','cloud_operator_saved_plan','ha_integration','ha_config_entry','cloud_operator_health','cloud_backend_health_provision','cloud_recovery_manifest','cloud_recovery_worker','cloud_recovery_inventory','cloud_account_recovery','cloud_recovery_jobs','cloud_recovery_rpc','cloud_recovery_transport','cloud_recovery_collection','cloud_recovery_service','cloud_operator_recovery_config','cloud_approved_recovery']
    while pending:
        name=pending.pop()
        if name in trees:continue
        data=sources[name].read_bytes();tree=ast.parse(data,filename=name+'.py')
        trees[name]=tree;raw[name]=data
        for node in ast.walk(tree):
            imports=([node.module] if isinstance(node,ast.ImportFrom) and not node.level else
                     [item.name for item in node.names] if isinstance(node,ast.Import) else [])
            for module in imports:
                root=module.split('.')[0]
                if root in sources:
                    if module!=root:raise ValueError('Unsupported local submodule import')
                    pending.append(root)
                else:external.add(root)
    class RelativeImports(ast.NodeTransformer):
        def visit_ImportFrom(self,node):
            if not node.level and node.module in trees:node.level=1
            return node
        def visit_Import(self,node):
            return [ast.ImportFrom(module=None,names=[item],level=1) if item.name in trees
                    else ast.Import(names=[item]) for item in node.names]
    files={PACKAGE+'/__init__.py':b'"""Reviewed operator library; no automatic setup or authority."""\n'}
    bootstrap=ast.parse("if __name__ == '__main__' and not __package__:\n import sys as _wa_sys\n from pathlib import Path as _WaPath\n _wa_sys.path.insert(0,str(_WaPath(__file__).resolve().parent.parent))\n __package__ = '"+PACKAGE+"'\n").body
    for name,tree in trees.items():
        tree=RelativeImports().visit(tree)
        if name=='cloud_artifact_check':
            targets=[node for node in tree.body if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CATALOG' for t in node.targets)]
            if len(targets)!=1:raise ValueError('Catalog binding changed')
            targets[0].value=ast.parse("Path(__file__).resolve().parent/'data/reviewed-artifact-bundles.json'",mode='eval').body
        # Direct script execution is only used in the isolated worker process;
        # normal package imports never alter HA's sys.path or bare module names.
        index=1 if tree.body and isinstance(tree.body[0],ast.Expr) and isinstance(tree.body[0].value,ast.Constant) and isinstance(tree.body[0].value.value,str) else 0
        tree.body[index:index]=bootstrap
        ast.fix_missing_locations(tree)
        text=ast.unparse(tree)+'\n';compile(text,name+'.py','exec')
        files[PACKAGE+'/'+name+'.py']=text.encode()
    files[PACKAGE+'/data/reviewed-artifact-bundles.json']=(ROOT/'docs/reviewed-artifact-bundles.json').read_bytes()
    manifest=dict(schema_version=1,package=PACKAGE,installed=False,execution_authorized=False,
        source_sha256={name:hashlib.sha256(data).hexdigest() for name,data in sorted(raw.items())},
        external_imports=sorted(external),sha256={name:hashlib.sha256(data).hexdigest() for name,data in sorted(files.items())})
    files['operator-bundle.json']=(json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w') as archive:
        for name,data in sorted(files.items()):
            entry=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0));entry.external_attr=0o100644<<16
            entry.compress_type=zipfile.ZIP_DEFLATED;archive.writestr(entry,data)
    return output.getvalue()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    try:
        data=build()
        fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as target:target.write(data)
        print('Operator code bundle prepared; not installed or configured.')
    except Exception:
        print('Operator bundle unavailable; verify source and a new output path.')
        return 2
    return 0


if __name__=='__main__':raise SystemExit(main())
