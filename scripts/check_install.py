"""Exercise Blender's ZIP installer inside a disposable BLENDER_USER_RESOURCES directory."""
from pathlib import Path
import hashlib
import sys
import bpy

sys.path.insert(0,str(Path(__file__).parent))
import check_web as qa

qa.disable_file_previews()
out = qa.BASE/sys.argv[-1]
def isolated(path):
    print("ISOLATED",path,flush=True)
    assert Path(path).resolve().is_relative_to(out.resolve()), "Refusing to edit user preferences"

isolated(bpy.utils.user_resource('CONFIG'))
name = 'cyrene_silk_oneclick'
legacy = bpy.app.version < (4,2,0)
archive = qa.package_path()
print('ARCHIVE',archive,hashlib.sha256(archive.read_bytes()).hexdigest(),flush=True)
if legacy:
    isolated(bpy.utils.user_resource('SCRIPTS'))
    assert bpy.ops.preferences.addon_install(filepath=str(archive)) == {'FINISHED'}
    assert bpy.ops.preferences.addon_enable(module=name) == {'FINISHED'}
else:
    repo = bpy.context.preferences.extensions.repos.get('user_default')
    if repo is None:
        repo = next(r for r in bpy.context.preferences.extensions.repos if r.module=='user_default')
    isolated(repo.directory)
    assert bpy.ops.extensions.package_install_files(filepath=str(archive),repo=repo.module,
                                                     enable_on_install=True) == {'FINISHED'}
    name = f'bl_ext.{repo.module}.{name}'
module = sys.modules[name]
isolated(module.__file__)
assert hasattr(bpy.types.Scene,'cyrene_silk')
print("PASS INSTALL",bpy.app.version,module.__file__,flush=True)
qa.install = lambda path: module
sys.argv = [sys.argv[0],'--',str(out),'fixture']
qa.run(unregister=False)

