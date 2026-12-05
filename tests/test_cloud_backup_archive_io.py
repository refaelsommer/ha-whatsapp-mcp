import io
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_backup_archive import _CheckedReader, _required_files, _required_permissions, _required_directory_permissions, _required_directories
from cloud_artifact_check import COMPONENTS


class BackupReaderTests(unittest.TestCase):
    def test_tar_member_can_rewind_after_header_probe(self):
        source=io.BytesIO()
        with tarfile.open(fileobj=source,mode='w') as archive:
            member=tarfile.TarInfo('component.tar');member.size=64
            archive.addfile(member,io.BytesIO(b'h'*32+b'p'*32))
        source.seek(0)
        checked=_CheckedReader(source,lambda:None)
        with tarfile.open(fileobj=checked,mode='r:') as archive:
            with archive.extractfile('component.tar') as member:
                wrapped=_CheckedReader(member,lambda:None)
                self.assertEqual(wrapped.read(32),b'h'*32)
                self.assertTrue(wrapped.seekable())
                wrapped.seek(0)
                self.assertEqual(wrapped.read(64),b'h'*32+b'p'*32)
        with self.assertRaises(ValueError):checked.read(2*1024*1024+1)


class RequiredContentTests(unittest.TestCase):
    def test_required_permissions_match_reviewed_public_source_paths(self):
        from cloud_protected_inventory import source_inventory, FEATURES
        public={'data/'+v['path'] for v in source_inventory('person-a',dict.fromkeys(FEATURES,False)).values() if v['public']}
        self.assertEqual(public,{'data/tls-cert.pem','data/tls-host'})
        for path in public:
            _required_permissions(path,0o644)
            for mode in (0o666,0o755,0o4644):
                with self.assertRaises(ValueError):_required_permissions(path,mode)
        for mode in (0o600,0o400):_required_permissions('data/options.json',mode)
        for mode in (0o644,0o660,0o700,0o4600,0):
            with self.assertRaises(ValueError):_required_permissions('data/options.json',mode)

    def manifest(self):
        return {role:{'data/session.db':dict(size=1024,sha256='a'*64)} for role in COMPONENTS}

    def test_exact_roster_copied_and_optional_mode_explicit(self):
        value=self.manifest();result=_required_files(value)
        value['person-a']['data/session.db']['size']=3
        self.assertEqual(result['person-a']['data/session.db']['size'],1024)
        self.assertIsNone(_required_files(None))

    def test_noncanonical_names_and_invalid_file_facts_rejected(self):
        for name in ('../secret','/data/x','data//x','./data/x','data/./x','data/../x','data/','a\\b','a\0b'):
            value=self.manifest();value['person-a']={name:dict(size=1,sha256='a'*64)}
            with self.subTest(name=name),self.assertRaises(ValueError):_required_files(value)
        for facts in ({'size':True,'sha256':'a'*64},{'size':-1,'sha256':'a'*64},
                      {'size':1,'sha256':'bad'},{'size':1,'sha256':'a'*64,'extra':True}):
            value=self.manifest();value['person-a']['data/session.db']=facts
            with self.assertRaises(ValueError):_required_files(value)

    def test_optional_expected_uid_and_gid_are_numeric_and_copied(self):
        for key in ('uid','gid'):
            value=self.manifest();value['person-a']['data/session.db'][key]=65532
            self.assertEqual(_required_files(value),value)
            for number in (True,-1,2147483648,'65532',None):
                value['person-a']['data/session.db'][key]=number
                with self.assertRaises(ValueError):_required_files(value)

    def test_device_identity_requires_account_whatsapp_database_and_sqlite_validation(self):
        value=self.manifest();path='data/store/whatsapp.db'
        value['person-a']={path:dict(size=1024,sha256='a'*64,sqlite=True,
                                    device_jid='31600000001:7@s.whatsapp.net')}
        for suffix in ('-wal','-shm','-journal'):value['person-a'][path+suffix]={'absent':True}
        self.assertEqual(_required_files(value),value)
        import copy
        for mode in ('wrong_path','not_sqlite','gateway','empty','control','duplicate'):
            changed=copy.deepcopy(value)
            if mode=='wrong_path':changed['person-a']['data/elsewhere.db']=changed['person-a'].pop(path)
            if mode=='not_sqlite':del changed['person-a'][path]['sqlite']
            if mode=='gateway':changed['gateway']=changed.pop('person-a');changed['person-a']=self.manifest()['person-a']
            if mode=='duplicate':changed['person-b']=copy.deepcopy(changed['person-a'])
            if mode=='empty':changed['person-a'][path]['device_jid']=''
            if mode=='control':changed['person-a'][path]['device_jid']='private\nidentity'
            with self.subTest(mode=mode),self.assertRaises(ValueError):_required_files(changed)

    def test_empty_missing_foreign_and_oversized_rosters_rejected(self):
        for value in ({},dict(self.manifest(),other={}),dict(self.manifest(),**{'person-a':{}}),
                      {role:{'data/'+str(i):dict(size=0,sha256='a'*64) for i in range(100)} for role in COMPONENTS}):
            with self.assertRaises(ValueError):_required_files(value)

    def test_absence_is_explicit_and_strict(self):
        value=self.manifest();value['person-a']['data/session.db-wal']={'absent':True}
        self.assertEqual(_required_files(value),value)
        for fact in ({'absent':False},{'absent':1},{'absent':True,'size':0},None):
            value['person-a']['data/session.db-wal']=fact
            with self.assertRaises(ValueError):_required_files(value)

    def test_sqlite_requires_bounded_image_and_all_sidecar_absences(self):
        value=self.manifest()
        for role in COMPONENTS:
            value[role]['data/session.db']['sqlite']=True
            for suffix in ('-wal','-shm','-journal'):value[role]['data/session.db'+suffix]={'absent':True}
        self.assertEqual(_required_files(value),value)
        for suffix in ('-wal','-shm','-journal'):
            changed={r:dict(items) for r,items in value.items()}
            del changed['person-a']['data/session.db'+suffix]
            with self.assertRaises(ValueError):_required_files(changed)
        value['person-a']['data/session.db']['size']=129*1024*1024
        with self.assertRaises(ValueError):_required_files(value)


class RequiredDirectoryModeTests(unittest.TestCase):
    def test_directory_modes_require_owner_access_without_special_or_write_bits(self):
        for mode in (0o500,0o700,0o750,0o755):_required_directory_permissions(mode)
        for mode in (True,None,'700',-1,0o10000,0o000,0o300,0o600,0o777,0o770,0o1700,0o2700,0o4700):
            with self.subTest(mode=mode),self.assertRaises(ValueError):_required_directory_permissions(mode)


class RequiredDirectoriesTests(unittest.TestCase):
    def fixture(self):
        return {r:{'data':dict(uid=0,gid=0,mode=0o700),
                   'data/empty':dict(uid=65532,gid=65532,mode=0o700)} for r in COMPONENTS}
    def test_exact_private_directory_facts_are_copied(self):
        value=self.fixture();checked=_required_directories(value)
        self.assertEqual(value,checked)
        value['person-a']['data/empty']['uid']=1
        self.assertEqual(checked['person-a']['data/empty']['uid'],65532)
        self.assertIsNone(_required_directories(None))
    def test_missing_roots_ancestors_and_invalid_metadata_rejected(self):
        import copy
        for mode in ('root','ancestor','path','uid','gid','mode','extra'):
            value=self.fixture()
            if mode=='root':del value['person-a']['data']
            elif mode=='ancestor':value['person-a']['data/missing/child']=dict(uid=0,gid=0,mode=0o700)
            elif mode=='path':value['person-a']['data/../outside']=dict(uid=0,gid=0,mode=0o700)
            elif mode=='extra':value['person-a']['data']['extra']=True
            else:value['person-a']['data'][mode]=True
            with self.subTest(mode=mode),self.assertRaises(ValueError):_required_directories(value)
