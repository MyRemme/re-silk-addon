import importlib.util,os,sys,hashlib
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1]
base=root/'handoff_assets/renders/v24_rework/pmx_fix52'
f=Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/extensions/blender_org/mmd_tools/core/pmx/__init__.py'
spec=importlib.util.spec_from_file_location('pmx',f)
pmx=importlib.util.module_from_spec(spec)
spec.loader.exec_module(pmx)
def roster(original=False):
    folder=root/'测试模型'
    def unique(pattern):
        matches=list(folder.rglob(pattern))
        if len(matches)!=1:raise ValueError((pattern,len(matches)))
        return matches[0]
    replacements=([folder/'新版'/f'{stem}.pmx' for stem in ('合并','身体')] if original
                  else [folder/'绯雪'/f'{stem}.pmx' for stem in ('绯雪','绯雪_二阶段')])
    return [unique('鸣潮_守岸人*.pmx'),*replacements,unique('心.pmx'),unique('心_二阶段.pmx')]
paths=roster(os.environ.get('RE_ORIGINAL_VMD')=='1')
def read(path):
    s=pmx.load(str(path))
    p=np.asarray([v.co for v in s.vertices])[:,[0,2,1]]*.1
    t=np.asarray(s.faces)
    mats=np.repeat(np.arange(len(s.materials)),[m.vertex_count//3 for m in s.materials])
    return s,p,t,mats
