"""Select a working Cycles GPU for Blender 5.2 background renders, never a CPU."""
import bpy


def configure(scene):
    assert bpy.app.background and scene.render.engine == 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 2
    scene.cycles.device = 'GPU'
    if hasattr(scene.cycles, 'denoising_use_gpu'):
        scene.cycles.denoising_use_gpu = True
    failures = []
    for backend in ('OPTIX', 'CUDA'):
        print('GPU probe', backend, flush=True)
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
            for device in prefs.devices:
                device.use = device.type == backend
            enabled = [d for d in prefs.devices if d.use]
            if not enabled or any(d.type != backend for d in enabled):
                raise RuntimeError('no usable GPU')
            # Enumeration alone does not guarantee that the driver compiles the kernel.
            objects = []
            trial = bpy.data.scenes.new('RE_GPU_check')
            try:
                trial.render.engine = 'CYCLES'
                trial.render.threads_mode = 'FIXED'
                trial.render.threads = 2
                trial.cycles.device = 'GPU'
                trial.cycles.samples = 1
                trial.cycles.use_denoising = False
                trial.render.resolution_x = trial.render.resolution_y = 32
                trial.render.resolution_percentage = 100
                for obj in scene.objects:
                    if obj.type in {'MESH', 'LIGHT', 'CAMERA'}:
                        probe = obj.copy()
                        objects.append(probe)
                        probe.hide_render = False
                        trial.collection.objects.link(probe)
                        if obj == scene.camera:
                            trial.camera = probe
                if bpy.ops.render.render(scene=trial.name) != {'FINISHED'}:
                    raise RuntimeError('kernel test cancelled')
            finally:
                bpy.data.scenes.remove(trial)
                for probe in objects:
                    bpy.data.objects.remove(probe, do_unlink=True)
        except (TypeError, RuntimeError) as exc:
            print('GPU test failed', backend, str(exc), flush=True)
            failures.append(f'{backend}: {exc}')
            continue
        print('DEVICE GPU', backend, [(d.name, d.type, d.use) for d in prefs.devices], flush=True)
        return backend
    raise RuntimeError('No working Cycles GPU. ' + ' / '.join(failures))
