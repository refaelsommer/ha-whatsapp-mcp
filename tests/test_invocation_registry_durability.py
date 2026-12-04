import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]


class RegistryDurabilityTests(unittest.TestCase):
    def modules(self):
        for account in ('whatsapp_mcp_refael','whatsapp_mcp_ortal'):
            spec=importlib.util.spec_from_file_location('durability_'+account,ROOT/account/'slack_signal.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            yield module

    def test_file_then_directory_sync_before_alias_return_and_fast_reuse(self):
        for module in self.modules():
            with tempfile.TemporaryDirectory() as directory:
                registry=module.WatchRegistry({},Path(directory)/'watches.json')
                observed=[];sync=os.fsync;replace=os.replace
                def fsync(fd):
                    observed.append('directory' if stat.S_ISDIR(os.fstat(fd).st_mode) else 'file')
                    sync(fd)
                def rename(*args):observed.append('rename');return replace(*args)
                with patch.object(module.os,'fsync',side_effect=fsync),patch.object(module.os,'replace',side_effect=rename):
                    alias=registry.register('1@s.whatsapp.net')
                    self.assertEqual(observed,['file','rename','directory'])
                    self.assertEqual(registry.register('1@s.whatsapp.net'),alias)
                    self.assertEqual(observed,['file','rename','directory'])
                self.assertEqual(list(Path(directory).glob('.slack-watches-*')),[])

    def test_failed_directory_sync_never_returns_publishable_alias(self):
        for module in self.modules():
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/'watches.json';registry=module.WatchRegistry({},path)
                sync=os.fsync
                def fail_directory(fd):
                    if stat.S_ISDIR(os.fstat(fd).st_mode):raise OSError('synthetic sync failure')
                    return sync(fd)
                with patch.object(module.os,'fsync',side_effect=fail_directory):
                    with self.assertRaises(OSError):registry.register('1@s.whatsapp.net')
                    self.assertNotIn('1@s.whatsapp.net',registry.lookup)
                    # Restart cannot take the alias fast path until the directory
                    # has successfully synced, even if the rename is visible.
                    with self.assertRaises(OSError):module.WatchRegistry({},path)
                persisted=module.WatchRegistry({},path)
                self.assertEqual(persisted.register('1@s.whatsapp.net'),persisted.lookup['1@s.whatsapp.net'])
                self.assertEqual(len(persisted.automatic),1)
                self.assertEqual(list(Path(directory).glob('.slack-watches-*')),[])


if __name__=='__main__':unittest.main()
