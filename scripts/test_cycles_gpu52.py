"""Exercise the backend selection contract without launching Blender."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import MagicMock, patch


class GPUSelection(unittest.TestCase):
    def setUp(self):
        self.devices = [NS(name=k, type=k, id=k, use=True) for k in ('CPU', 'CUDA', 'OPTIX')]
        self.prefs = NS(devices=self.devices, refresh_devices=lambda: None, compute_device_type='NONE')
        self.prefs.get_devices_for_type = lambda backend: self.devices
        self.prefs.has_active_device = lambda: any(d.use and d.type != 'CPU' for d in self.devices)
        self.trials = []
        self.live = []
        self.fail = set()
        self.scene = NS(render=NS(engine='CYCLES'), cycles=NS(device='CPU', denoising_use_gpu=False), objects=[])

        def new(name):
            trial = NS(name=name, render=NS(), cycles=NS(), collection=MagicMock())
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
        data = NS(scenes=NS(new=new, remove=self.live.remove), cameras=MagicMock(),
                  meshes=MagicMock(), objects=MagicMock())
        bpy = NS(app=NS(background=True), context=NS(preferences=prefs),
                 ops=NS(render=NS(render=render)), data=data)
        self.bpy = bpy
        src = Path(__file__).resolve().parents[1] / 'src' / 'cyrene_silk_oneclick'
        spec = importlib.util.spec_from_file_location('test_backend', src / 'cycles_gpu52.py')
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, bpy=bpy):
            spec.loader.exec_module(self.module)

    def select(self):
        with contextlib.redirect_stdout(io.StringIO()):
            result = self.module.configure(self.scene)
        self.assert_gpu()
        return result

    def assert_gpu(self):
        self.assertFalse(self.devices[0].use)
        self.assertEqual(self.scene.cycles.device, 'GPU')

    def tearDown(self):
        self.assertEqual(self.live, [])
        for blocks in (self.bpy.data.cameras, self.bpy.data.meshes, self.bpy.data.objects):
            self.assertEqual(blocks.new.call_count, blocks.remove.call_count)

    def test_direct_cuda_only(self):
        self.assertEqual(self.select(), 'CUDA')
        self.assertEqual(self.trials, ['CUDA'])
        self.assertTrue(self.scene.cycles.denoising_use_gpu)

    def test_probe_cuda_for_each_job(self):
        self.select()
        self.select()
        self.assertEqual(self.trials, ['CUDA', 'CUDA'])

    def test_reject_engine_change(self):
        backend = self.select()
        self.scene.render.engine = 'BLENDER_EEVEE'
        with self.assertRaisesRegex(RuntimeError, 'engine changed'):
            self.module.check_device(self.scene, backend)

    def test_missing_optix(self):
        self.devices.pop()
        self.assertEqual(self.select(), 'CUDA')
        self.assertEqual(self.trials, ['CUDA'])

    def test_disconnected_devices_in_preferences_never_render(self):
        self.prefs.get_devices_for_type = lambda backend: [self.devices[0]]
        with self.assertRaisesRegex(RuntimeError, 'CUDA'):
            self.select()
        self.assertEqual(self.trials, [])

    def test_reject_cpu_reenabled_between_frames(self):
        backend = self.select()
        self.devices[0].use = True
        with self.assertRaisesRegex(RuntimeError, 'exclusive'):
            self.module.check_device(self.scene, backend)

    def test_cuda_failure_never_tries_another_backend(self):
        self.fail.add('CUDA')
        with self.assertRaisesRegex(RuntimeError, 'CUDA'):
            self.select()
        self.assert_gpu()
        self.assertEqual(self.trials, ['CUDA'])

    def test_sequence_restores_preferences_even_on_failure(self):
        self.bpy.app.background = False
        self.devices[1].use = False
        for failures in (set(), {'CUDA'}):
            with self.subTest(failures=failures), contextlib.redirect_stdout(io.StringIO()):
                self.fail = failures
                expected = 'No working Cycles GPU' if failures else 'interrupted'
                with self.assertRaisesRegex(RuntimeError, expected):
                    with self.module.sequence_device(self.scene) as backend:
                        self.assert_gpu()
                        self.assertEqual(backend, 'CUDA')
                        raise RuntimeError('interrupted')
                self.assertEqual(self.prefs.compute_device_type, 'NONE')
                self.assertEqual([d.use for d in self.devices], [True, False, True])
                self.assertEqual(self.scene.cycles.device, 'CPU')
                self.assertFalse(self.scene.cycles.denoising_use_gpu)

    def test_non_cycles_no_probe(self):
        self.scene.render.engine = 'BLENDER_EEVEE'
        with self.module.sequence_device(self.scene) as backend:
            self.assertIsNone(backend)
        self.assertEqual(self.trials, [])

    def test_background_script_calls_shared_probe(self):
        spec = importlib.util.spec_from_file_location('entry', Path(__file__).with_name('cycles_gpu52.py'))
        entry = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, bpy=self.bpy), contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(entry)
            self.assertEqual(entry.configure(self.scene), 'CUDA')
        self.assert_gpu()
