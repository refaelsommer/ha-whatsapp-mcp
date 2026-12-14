"""Local installation boundaries, with no real credentials, model or recognition."""
from pathlib import Path
from hashlib import sha256
import json
import runpy
import tempfile
import unittest


BUILD=Path(__file__).resolve().parents[2]/'scripts/dot-voice-build'
stage=runpy.run_path(str(BUILD/'stage-service.py'))


class Stage(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.dest=self.root/'candidate'
        def fake(name):
            file=self.root/name
            file.write_bytes(b'fixture')
            file.chmod(0o400)
            return dict(path=str(file),sha256=sha256(b'fixture').hexdigest())
        (self.root/'model').mkdir()
        model={n:fake('model/'+n)['sha256'] for n in ('model.bin','vocabulary.txt','tokenizer.json','config.json')}
        self.deps=dict(model=model,model_dir=str(self.root/'model'),ffmpeg=fake('ffmpeg'),
                       python=dict(fake('python'),version='fixture'),node=dict(fake('node'),version='fixture'))
        self.files=json.loads((BUILD/'service-pins.json').read_text())

    def test_stage_is_independent_and_never_replaces(self):
        pin=stage['stage'](self.dest,self.deps,self.files)
        self.assertEqual(stage['load'](self.dest/'manifest.json',pin)['files'],self.files)
        self.assertEqual({p.name for p in self.dest.iterdir()},set(self.files)|{'manifest.json'})
        with self.assertRaises(FileExistsError):
            stage['stage'](self.dest,self.deps,self.files)
        self.assertEqual(stage['load'](self.dest/'manifest.json',pin)['version'],1)

    def test_changed_pins_leave_no_bundle(self):
        with self.assertRaises(ValueError):
            stage['stage'](self.dest,self.deps,dict(self.files,**{'voice_pipeline.py':'0'*64}))
        self.assertFalse(self.dest.exists())
        with self.assertRaises(ValueError):
            stage['stage'](self.dest,dict(self.deps,secret='forbidden'),self.files)
        self.assertFalse(self.dest.exists())
        with self.assertRaises(ValueError):
            stage['load'](BUILD/'service-pins.json','0'*64)

    def test_every_relay_module_requires_an_independent_pin(self):
        for name in ('dot_voice_authority.mjs','dot_voice_courier.mjs','dot_voice_relay.mjs'):
            with self.subTest(module=name):
                missing=self.files.copy()
                del missing[name]
                for files in (missing, {**self.files,name:'0'*64}):
                    with self.assertRaises(ValueError):
                        stage['stage'](self.dest,self.deps,files)
                    self.assertFalse(self.dest.exists())


if __name__=='__main__':
    unittest.main()
