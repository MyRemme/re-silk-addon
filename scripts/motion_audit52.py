"""Replay armature-space MMD deformation matrices. Audit independent shoe and skin triangles."""
import bpy,json
import numpy as np
from mathutils import Matrix,Vector
from mathutils.bvhtree import BVHTree
from collections import Counter

class Motion:
    def __init__(self,base,i,options):
        raw=np.load(base/f'rig{i}.npz')
        self.info=json.loads((base/f'rig{i}.json').read_text(encoding='utf8'))
        self.names=list(raw['names'])
        self.mat=raw['mat']
        self.i=i
        self.options=options
        self.refs={}
    def bind(self,rig,rest,digest,model,ids,obj,body,a):
        assert digest==self.info['sha256']
        self.rig,self.rest,self.ids,self.obj,self.body=rig,rest,ids,obj,body
        self.parts=[m.name for m in model.materials]
        if 'fit' in self.options:
            self.options.remove('fit')
            from cyrene_silk_oneclick import mmd_fit
            for ob in bpy.context.selected_objects:ob.select_set(False)
            obj.select_set(True)
            rest.select_set(True)
            bpy.context.view_layer.objects.active=obj
            assert bpy.ops.cyrene_silk.mmd_fit()=={'FINISHED'}
            assert rest.get(mmd_fit.TAG) and rest.get(mmd_fit.TAG)==obj.get(mmd_fit.TAG)
            rest.select_set(False)
            print('MMD STACK',[(mod.name,getattr(mod,'levels',None)) for mod in rest.modifiers],flush=True)
        self.drivers=[]
        for j in rig.pose.bones:
            assert j.name in self.names,j.name
            local=j.bone.matrix_local.copy()
            self.drivers.append((j,self.names.index(j.name),local.inverted(),local))
        print('DRIVERS',len(self.drivers),flush=True)
    def pose(self,f):
        if getattr(self,'rendering',False):bpy.context.scene.frame_set(f or 1)
        for j,k,inv,local in self.drivers:
            j.matrix_basis=inv@Matrix(self.mat[f-1,k])@local if f else Matrix.Identity(4)
        bpy.context.view_layer.update()
    def test(self,tree,p,t,mode,f,kind,bp,bt):
        if not kind:
            mesh=self.rest.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            if mode=='OFF' and f in (1,19,41):
                cross=[(i,j) for i,j in tree.overlap(tree) if i<j and not set(bt[i])&set(bt[j])]
                print('SELF',f,len(cross),bp[bt[cross[0][0]]].mean(0) if cross else '',flush=True)
            self.acc=BVHTree.FromObject(self.rest,bpy.context.evaluated_depsgraph_get())
            self.ids=np.empty(len(mesh.polygons),'i')
            mesh.polygons.foreach_get('material_index',self.ids)
            base=self.acc.overlap(tree)
            self.worn={j for j,_ in base}
            self.row={'skin_parts':dict(Counter(self.parts[self.ids[j]] for j,_ in base)),'shoe_skin':len(base),'shoe_skin_faces':len(self.worn),'contact':[]}
            if f==1:print('BASE',Counter(self.parts[self.ids[j]] for j in self.worn),flush=True)
        if kind:
            mesh=self.obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            starts=np.empty(len(mesh.polygons),'i')
            mesh.polygons.foreach_get('loop_start',starts)
            vert=np.empty(len(mesh.loops),'i')
            mesh.loops.foreach_get('vertex_index',vert)
            hem=np.empty_like(p)
            mesh.attributes['RE_Hem_Data'].data.foreach_get('vector',hem.ravel())
            pipefaces=hem[vert[starts],1]>.25
            assert pipefaces.any()
            shell=BVHTree.FromObject(self.obj,bpy.context.evaluated_depsgraph_get())
            hits=[(u,v) for u,v in self.acc.overlap(shell) if pipefaces[v]]
        else:
            ix,faces=np.unique(t,return_inverse=True)
            shell=BVHTree.FromPolygons(p[ix].tolist(),faces.reshape(-1,3).tolist(),all_triangles=True)
            hits=self.acc.overlap(shell)
        if hasattr(self,'garments'):self.garments(tree,shell,kind,pipefaces if kind else None,mode,f)
        new=[(j,k) for j,k in hits if j not in self.worn]
        self.row['contact'].append(dict(pairs=len(hits),extra=len(new),faces=len({j for j,k in new}),
                       parts=dict(Counter(self.parts[self.ids[j]] for j,k in hits)),extra_parts=dict(Counter(self.parts[self.ids[j]] for j,k in new))))
        return [(u,v) for u,v in tree.overlap(shell) if pipefaces[v]] if kind else tree.overlap(shell)
    def finish(self,row,q,tr,mask,pipe,mesh):
        row.update(self.row)
        if row['mode']!='THONG':return
        if not self.refs:
            self.refs['p']=q[~pipe].copy()
            self.refs['mask']=mask[~pipe].copy()
            core=tr[(mask&~pipe)[tr].all(1)]
            core=core[(q[core,2].max(1)<.115)&(q[core,1].mean(1)<.04)]
            e=np.unique(np.sort(np.concatenate([core[:,:2],core[:,1:],core[:,::2]])),axis=0)
            self.refs['e']=(np.cumsum(~pipe)-1)[e[np.linalg.norm(q[e[:,0]]-q[e[:,1]],axis=1)>.00045]]
        e=self.refs['e'];p=self.refs['p']
        q=q[~pipe]
        assert len(e)>5 and len(p)==len(q) and np.array_equal(mask[~pipe],self.refs['mask'])
        strain=np.linalg.norm(q[e[:,0]]-q[e[:,1]],axis=1)/np.linalg.norm(p[e[:,0]]-p[e[:,1]],axis=1)
        row['edge_ratio']=np.percentile(strain,[0,1,50,99,100]).round(4).tolist()
        row['edges']=len(e)
    def run(self,ops,o,m,a,inspect,out):
        data=[]
        samples=list(map(int,self.options)) or range(1,65)
        for mode in ('OFF','THONG','SANDAL'):
            self.pose(0)
            a.get_stocking_shader_group_node(o).inputs[m.DENIER].default_value=30 if mode=='SANDAL' else 60
            bpy.context.scene.cyrene_silk.open_toe_piping=mode!='OFF'
            if mode!='OFF':assert ops.set_open_toe_preset(mode=mode)=={'FINISHED'}
            for f in samples:
                self.pose(f)
                row=inspect(mode,f)
                data.append(row)
                with (out/'progress.jsonl').open('a',encoding='utf8') as stream:print(json.dumps(row,ensure_ascii=False),file=stream)
        self.pose(0)
        assert ops.set_open_toe_preset(mode='OFF')=={'FINISHED'}
        (out/'poses.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        if self.obj.get('re_silk_mmd_owner'):
            assert bpy.ops.cyrene_silk.mmd_fit()=={'FINISHED'}
            assert not any(ob.get('re_silk_mmd_owner') for ob in (o,self.rest,self.body))
            from mmd52_checks import validate_motion
            validate_motion(data,self.info,samples)
        print('DYNAMIC END',self.i,len(data),flush=True)
    def render(self,setup,recipes,shot,views,ground,ops):
        self.rendering=True
        ground.location.z-=.004
        for label in ('thong','knit','sandal'):
            if self.options and label not in self.options and 'stills' not in self.options:continue
            self.pose(0)
            params=setup(**recipes[label])
            params['name']=label
            assert self.obj.modifiers.get('RE_MMD_Knee') and self.rest.modifiers.get('RE_MMD_Shoe')
            # A single wide orthographic rig for the whole clip keeps all moving toes and knees in frame.
            center=(0,-.072,.396)
            for tag,direction in [('front',(0,-1,.095)),('side',(1,0,.072)),('back',(0,1,.095))]:
                views[tag]=(center,direction,.914,1.9)
            views['walk']=((0,-.064,.363),(.59,-1,.16),.836,1.8)
            self.pose(19)
            for view in ('front','side','back'):
                shot(label+'_'+view,view,(616,832),10,params)
            for f in (19,41,56):
                self.pose(f)
                side='右' if f==41 else '左'
                sign=-1 if f==41 else 1
                ankle=Vector(self.info['frames'][f-1]['ankles'][int(sign<0)])
                toe=self.rig.pose.bones[side+'足先EX'].head.copy()
                focus=ankle.lerp(toe,.75)
                if f==56:
                    focus=self.rig.pose.bones['左ひざD'].head.copy()
                    views['knee']=(tuple(focus),(.93,-.49,.24),.392,.75)
                    shot(label+'_knee','knee',(576,576),14,params)
                else:
                    views['foot']=(tuple(focus),(.39*sign,-.95,1.12),.345,.69)
                    shot(label+('_left' if f==19 else '_right'),'foot',(608,608),16,params)
                    if self.i in (1,2) and f==19 and label=='thong':
                        self.rest.hide_render=True
                        views['inside']=(tuple(focus),(.71,-.9,.56),.245,.69)
                        shot(label+'_inside','inside',(608,608),16,params)
                        self.rest.hide_render=False
            if label=='thong' and 'stills' not in self.options:
                for f in (1,12,19,25,30,35,41,46,50,56,64):
                    self.pose(f)
                    shot('walk_%03d'%f,'walk',(448,640),10,params)
    def skin_audit(self,out,surface,rest,a):
        # Separate nonadjacent original skin triangles from garment collisions.
        rows=[]
        for fitted in (False,True):
            if fitted:
                self.pose(0)
                a.mmd_fit.knee(self.body,self.body)
            for f in range(1,65):
                self.pose(f)
                p,t=surface(self.body)
                tree=BVHTree.FromPolygons(p.tolist(),t.tolist(),all_triangles=True)
                pairs=[(j,k) for j,k in tree.overlap(tree) if j<k and not set(t[j])&set(t[k])]
                heights=np.asarray([rest[t[j]].mean(0)[2] for j,k in pairs])
                rows.append(dict(frame=f,fit=fitted,pairs=len(pairs),foot=int((heights<.23).sum()),
                    high=float(heights.max(initial=0))))
            print('SKIN',fitted,max(x['pairs'] for x in rows[-64:]),max(x['high'] for x in rows[-64:]),flush=True)
        (out/'skin.json').write_text(json.dumps(rows),encoding='utf8')
