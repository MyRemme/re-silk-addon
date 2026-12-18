"""Shared Cycles GPU selection for the add-on and background render scripts."""
from contextlib import ExitStack, contextmanager

import bpy


@contextmanager
def sequence_device(scene):
    """Scope changes to one render job, including a cancelled or failed probe."""
    if scene.render.engine != 'CYCLES':
        yield None
        return
    prefs = bpy.context.preferences.addons['cycles'].preferences
    backend = prefs.compute_device_type
    prefs.refresh_devices()
    devices = {(d.type, d.id): d.use for d in prefs.devices}
    previous = scene.cycles.device
    denoise = getattr(scene.cycles, 'denoising_use_gpu', None)
    try:
        yield configure(scene)
    finally:
        scene.cycles.device = previous
        if denoise is not None:
            scene.cycles.denoising_use_gpu = denoise
        prefs.compute_device_type = backend
        for d in prefs.devices:
            d.use = devices.get((d.type, d.id), False)


def _probe():
    # Compile a real kernel without cloning the user's rigs or hidden geometry.
    with ExitStack() as cleanup:
        trial = bpy.data.scenes.new('RE_GPU_check')
        cleanup.callback(bpy.data.scenes.remove, trial)
        trial.render.engine = 'CYCLES'
        trial.render.threads_mode = 'FIXED'
        trial.render.threads = 2
        trial.cycles.device = 'GPU'
        trial.cycles.samples = 1
        trial.cycles.use_denoising = False
        trial.render.resolution_x = trial.render.resolution_y = 32
        trial.render.resolution_percentage = 100

        def add_object(collection):
            data = collection.new('RE_GPU_check')
            cleanup.callback(collection.remove, data)
            obj = bpy.data.objects.new('RE_GPU_check', data)
            cleanup.callback(bpy.data.objects.remove, obj, do_unlink=True)
            trial.collection.objects.link(obj)
            return obj

        trial.camera = add_object(bpy.data.cameras)
        trial.camera.location.z = 3
        triangle = add_object(bpy.data.meshes)
        triangle.data.from_pydata([(-1, -1, 0), (1, -1, 0), (0, 1, 0)], [], [(0, 1, 2)])
        if bpy.ops.render.render(scene=trial.name) != {'FINISHED'}:
            raise RuntimeError('kernel test cancelled')


def check_device(scene, backend):
    """Fail closed if animation or a handler changes devices between frames."""
    if scene.render.engine != 'CYCLES':
        return
    prefs = bpy.context.preferences.addons['cycles'].preferences
    if (backend not in ('OPTIX', 'CUDA') or prefs.compute_device_type != backend
            or scene.cycles.device != 'GPU' or not prefs.has_active_device()
            or any(d.use and d.type != backend for d in prefs.devices)):
        raise RuntimeError(f'No exclusive {backend} GPU available')


def configure(scene):
    if scene.render.engine != 'CYCLES':
        raise ValueError('Expected a Cycles scene')
    prefs = bpy.context.preferences.addons['cycles'].preferences
    scene.cycles.device = 'GPU'
    if hasattr(scene.cycles, 'denoising_use_gpu'):
        scene.cycles.denoising_use_gpu = True
    failures = []
    for backend in ('OPTIX', 'CUDA'):
        print('GPU probe', backend, flush=True)
        try:
            prefs.compute_device_type = backend
            # prefs.devices may include saved entries for disconnected GPUs.
            live = {d.id for d in prefs.get_devices_for_type(backend) if d.type == backend}
            for device in prefs.devices:
                device.use = device.type == backend and device.id in live
            check_device(scene, backend)
            _probe()
        except (TypeError, RuntimeError) as exc:
            print('GPU test failed', backend, str(exc), flush=True)
            failures.append(f'{backend}: {exc}')
            continue
        print('DEVICE GPU', backend, [(d.name, d.type, d.use) for d in prefs.devices], flush=True)
        return backend
    raise RuntimeError('No working Cycles GPU. ' + ' / '.join(failures))
