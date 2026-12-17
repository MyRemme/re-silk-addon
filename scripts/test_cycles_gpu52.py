"""Exercise the backend selection contract without launching Blender."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch


class GPUSelection(unittest.TestCase):
    def setUp(self):
        self.devices = [NS(name=k, type=k, use=True) for k in ('CPU', 'CUDA', 'OPTIX')]
        self.prefs = NS(devices=self.devices, refresh_devices=lambda: None)
        self.trials = []
        self.live = []
        self.fail = set()
        self.scene = NS(render=NS(engine='CYCLES'), cycles=NS(), objects=[])

        def new(name):
            trial = NS(name=name, render=NS(), cycles=NS())
            self.live.append(trial)
            return trial

        def render(scene):
            backend = self.prefs.compute_device_type
            self.assertEqual([d.type for d in self.devices if d.use], [backend])
            self.assertEqual(self.live[0].cycles.device, 'GPU')
            self.trials.append(backend)
            if backend in self.fail:
                raise RuntimeError('kernel unavailable')
            return {'FINISHED'}

        prefs = NS(addons={'cycles': NS(preferences=self.prefs)})
        bpy = NS(app=NS(background=True), context=NS(preferences=prefs),
                 ops=NS(render=NS(render=render)), data=NS(scenes=NS(new=new, remove=self.live.remove)))
        spec = importlib.util.spec_from_file_location('test_backend', Path(__file__).with_name('cycles_gpu52.py'))
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, bpy=bpy):
            spec.loader.exec_module(self.module)

    def select(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.module.configure(self.scene)

    def tearDown(self):
        self.assertFalse(self.devices[0].use)
        self.assertEqual(self.scene.cycles.device, 'GPU')
        self.assertEqual(self.live, [])

    def test_optix_first(self):
        self.assertEqual(self.select(), 'OPTIX')
        self.assertEqual(self.trials, ['OPTIX'])

    def test_retry_optix_after_previous_fallback(self):
        self.fail.add('OPTIX')
        self.assertEqual(self.select(), 'CUDA')
        self.fail.clear()
        self.assertEqual(self.select(), 'OPTIX')
        self.assertEqual(self.trials, ['OPTIX', 'CUDA', 'OPTIX'])

    def test_missing_optix(self):
        self.devices.pop()
        self.assertEqual(self.select(), 'CUDA')
        self.assertEqual(self.trials, ['CUDA'])

    def test_both_fail(self):
        self.fail.update(('OPTIX', 'CUDA'))
        with self.assertRaisesRegex(RuntimeError, 'OPTIX.*CUDA'):
            self.select()
        self.assertEqual(self.trials, ['OPTIX', 'CUDA'])
