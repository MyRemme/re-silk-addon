"""VMD replay, garment contact and material knee strain measurements."""
from motion_audit52 import Motion
import bpy, numpy as np, json, math
from mathutils import Vector
class Dance(Motion):
    def bind(self,rig,rest,digest,model,ids,obj,body,a):
        super().bind(rig,rest,digest,model,ids,obj,body,a)
        self.a=a
        self.obj=obj
        self.knee_ref={}
        self.count=len(self.info['frames'])
        self.weights={}
        for key in ('WHITE_60D','MATTE_FLESH','BLACK_60D'):
            defaults=a.materials.get_factory_defaults(key,'CYCLES')
            self.weights[key]=defaults.get(a.materials.STRETCH)
        print('MATERIALS',self.weights,flush=True)
    def pose(self,f):
        if getattr(self,'rendering',False):bpy.context.scene.frame_set(f or 1)
        from mathutils import Matrix
        for j,k,inv,local in self.drivers:
            j.matrix_basis=inv@Matrix(self.mat[f-1,k])@local if f else Matrix.Identity(4)
        bpy.context.view_layer.update()
        if self.original and self.body.modifiers.get('RE_Contact_Field'):
            from cyrene_silk_oneclick.surface_contact import response
            self.pressure=response((self.body,self.obj,self.rest,*getattr(self,'extra',())))
            if self.pressure['leg_pairs']:print('CONTACT',f,self.pressure,flush=True)
    def knee(self,mesh,q,t,pipe,row):
        frame=row['frame'];mode=row['mode']
        if mode not in self.knee_ref:
            print('ATTR',[(x.name,x.domain,x.data_type) for x in mesh.attributes][:48],flush=True)
            idx=np.cumsum(~pipe)-1
            rest=q[~pipe].copy()
            edges=t[(~pipe)[t].all(1)]
            e=np.unique(np.sort(np.concatenate([edges[:,:2],edges[:,1:],edges[:,::2]])),axis=0)
            e=idx[e]
            ref=np.linalg.norm(rest[e[:,0]]-rest[e[:,1]],axis=1)
            zones=[]
            for d in '左右':
                center=np.array(self.rig.pose.bones[d+'ひざD'].head)
                pick=np.linalg.norm(rest-center,axis=1)<.119
                keep=pick[e].all(1)&(ref>.0005)
                assert keep.sum()>10
                zones.append((pick,e[keep],ref[keep]))
            self.knee_ref[mode]=zones
        attr=mesh.attributes.get('knee_stretch')
        if attr is not None:
            vals=np.empty(len(q),'f')
            attr.data.foreach_get('value',vals)
            vals=vals[~pipe]
            assert np.isfinite(vals).all()
        x=q[~pipe]
        row['knees']=[]
        for pick,e,ref in self.knee_ref[mode]:
            ratio=np.linalg.norm(x[e[:,0]]-x[e[:,1]],axis=1)/ref
            row['knees'].append(dict(edge=np.percentile(ratio,[1,50,99]).tolist(),
                stretch=np.percentile(vals[pick],[1,50,95,100]).tolist() if attr else None))
        row['angles']=self.info['frames'][frame-1]['angles']
    def audit_sequence(self, mode, frames, out):
        """Replay the captured original IK and clothing matrices through the live fitter."""
        import hashlib, time
        from cyrene_silk_oneclick.surface_contact import FrameFit
        assert self.original and not self.info.get('clearance') and not self.rig.animation_data
        self.rendering=True
        scene=bpy.context.scene
        if self.benchmark:
            from cycles_gpu52 import configure
            from cyrene_silk_oneclick.cycles_gpu52 import check_device
            from mathutils import Vector
            scene.render.resolution_x=scene.render.resolution_y=256
            scene.cycles.samples=2
            scene.cycles.use_denoising=False
            scene.camera.location=(.32,-2.8,.72)
            scene.camera.rotation_euler=(Vector((0,0,.56))-scene.camera.location).to_track_quat('-Z','Y').to_euler()
            scene.camera.data.type='ORTHO'
            scene.camera.data.ortho_scale=1.75
            backend=configure(scene)
        sources=(self.obj,self.body,self.rest,self.outer)
        def state():
            return len(bpy.data.objects),len(bpy.data.meshes),[ob.hide_render for ob in sources]
        before=state()
        import inspect
        kwargs={'render_only':True} if 'render_only' in inspect.signature(FrameFit).parameters else {}
        fit=FrameFit(*sources,**kwargs)
        try:
            with (out/f'{mode}-sequence.jsonl').open('x',encoding='utf8') as stream:
                for f in frames:
                    start=time.perf_counter()
                    fit.release_frame()
                    self.pose(f)
                    assert fit.resume_frame()
                    ready=time.perf_counter()
                    if self.profile and f==frames[0]:
                        import cProfile
                        profiler=cProfile.Profile()
                        data,report=profiler.runcall(fit.prepare,mode)
                        profiler.dump_stats(str(out/f'{mode}.prof'))
                    else:
                        data,report=fit.prepare(mode)
                    end=time.perf_counter()
                    render_s=0.
                    if self.benchmark:
                        scene.render.filepath=str(out/f'{mode}-{f:03}.png')
                        check_device(scene,backend)
                        assert bpy.ops.render.render(write_still=True)=={'FINISHED'}
                        render_s=time.perf_counter()-end
                    assert state()[:2]==(before[0]+len(fit.copies),before[1]+len(fit.copies))
                    hashes={}
                    for key,ob in fit.copies.items():
                        xyz=np.empty((len(ob.data.vertices),3),'f')
                        ob.data.vertices.foreach_get('co',xyz.ravel())
                        assert np.isfinite(xyz).all() and np.array_equal(data[key],xyz)
                        hashes[key]=hashlib.sha256(xyz).hexdigest()
                    row=dict(frame=f,mode=mode,pose_s=ready-start,fit_s=end-ready,render_s=render_s,
                             matrices=hashlib.sha256(self.mat[f-1]).hexdigest(),copies=hashes,**report)
                    print(json.dumps(row,ensure_ascii=False),file=stream,flush=True)
                    if f%20==0 or not report['ok'] or f==1:
                        print('SEQUENCE',mode,f,round(end-ready,4),report,flush=True)
        finally:
            fit.close()
            self.rendering=False
        assert before==state()
        print('CLEAN SEQUENCE',mode,len(frames),self.info['vmd_sha'],flush=True)

    def run(self,ops,o,m,a,inspect,out):
        rows=[]
        # Fit and identify the knee/foot regions in bind space, before the VMD moves across X.
        self.capture='capture' in self.options
        if self.capture:self.options.remove('capture')
        audit='sequence' in self.options
        if audit:self.options.remove('sequence')
        self.benchmark='benchmark' in self.options
        self.profile='profile' in self.options
        only_thong='thong' in self.options
        only_closed='closed' in self.options
        self.options=[v for v in self.options if v not in ('benchmark','profile','thong','closed')]
        samples=list(map(int,self.options)) or range(1,self.count+1)
        for mode,key in [('THONG','WHITE_60D'),('OFF','MATTE_FLESH')]:
            if audit and ((only_thong and mode=='OFF') or (only_closed and mode=='THONG')):continue
            self.pose(0)
            if hasattr(self,'seam'):
                bpy.data.objects.remove(self.seam,do_unlink=True)
                del self.seam
            if o.get(a.toe_web.CLOSED):assert ops.set_open_toe_preset(mode='OFF')=={'FINISHED'}
            assert ops.switch_preset(preset=key)=={'FINISHED'}
            node=a.get_stocking_shader_group_node(o)
            for k,v in m.get_factory_defaults(key,'CYCLES').items():node.inputs[k].default_value=v
            bpy.context.scene.cyrene_silk.open_toe_piping=mode=='THONG'
            if mode=='THONG':assert ops.set_open_toe_preset(mode=mode)=={'FINISHED'}
            if self.original:
                pos=np.array([v.co[:] for v in o.data.vertices],dtype='f')
                attr=o.data.attributes.get('RE_RestXYZ') or o.data.attributes.new('RE_RestXYZ','FLOAT_VECTOR','POINT')
                attr.data.foreach_set('vector',pos.ravel())
            self.insert_x=np.array([v.co.x for v in o.data.vertices])
            self.pose(0)
            if audit:
                self.audit_sequence(mode,samples,out)
                continue
            if not self.capture:inspect(mode,1)
            for f in samples:
                self.pose(f)
                r=inspect(mode,f)
                rows.append(r)
                with (out/'frames.jsonl').open('a',encoding='utf8') as file:print(json.dumps(r,ensure_ascii=False),file=file)
        (out/'frames.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
        print('DANCE END',len(rows),flush=True)
    def scene(self,s,outer,cam,lights,a,st,body,rest,out):
        self.outer=outer
        self.out=out
        rest.hide_render=True
        outer.hide_render=False
        model,p,t,ids,selected,layer,bind,skin_object,part,_,_=self.subset
        if self.replaced:
            mask=(ids==3)&(p[t,2].max(1)<.3)
            nail=part(mask,'PMX_Nails')
            skin_object(nail,t[mask])
        if self.i in (3,4):
            mask=ids==(39 if self.i==3 else 35)
            assert mask.any()
            nail=part(mask,'PMX_Nails')
            skin_object(nail,t[mask])
        if self.original:
            from cyrene_silk_oneclick.surface_contact import add_field
            self.extra=[ob for ob in s.objects if ob.name=='PMX_Nails']
            for ob in self.extra:add_field(ob,body)
        s.render.image_settings.compression=15
        s.cycles.max_bounces=2
        s.cycles.transparent_max_bounces=9
        s.cycles.use_animated_seed=False
        s.frame_end=self.count
        s.render.fps=30
        for ob,offset in lights:
            if offset is not None and ob.type=='LIGHT' and ob.data.type=='AREA':
                ob.data.size_y=1.7
                ob.data.energy*=1.2

    def render(self,setup,recipes,shot,views,ground,ops):
        if self.original:return self.render_original(setup,recipes,shot,views,ground,ops)
        self.rendering=True
        ground.location.z=-.035
        views['dance']=((0,-.01,.582),(.145,-1,.115),1.395,2.8)
        frames=list(map(int,self.options)) or range(1,self.count+1)
        for name,options in [('velvet',dict(toe='THONG',pipe=True)),('matte',{})]:
            self.pose(0)
            if hasattr(self,'seam'):
                bpy.data.objects.remove(self.seam,do_unlink=True)
                del self.seam
            params=setup(**recipes[name],**options)
            params.update(heels_hidden=True,ik=self.info['ik'],vmd=self.info['vmd_sha'])
            assert self.rest.hide_render and not self.outer.hide_render
            self.insert_x=np.array([v.co.x for v in self.obj.data.vertices])
            mode=params['toe']
            self.pose(0)
            self.inspect(mode,1)
            # Render an evaluated mesh to avoid running the high-density trim
            # generator twice. Keep named shading attributes and UVs intact.
            frozen=bpy.data.objects.new('Evaluated stocking',bpy.data.meshes.new('Frame'))
            bpy.context.scene.collection.objects.link(frozen)
            self.obj.hide_render=True
            for f in frames:
                self.pose(f)
                row=self.inspect(mode,f)
                with (self.out/'frames.jsonl').open('a',encoding='utf8') as fp:print(json.dumps(row,ensure_ascii=False),file=fp)
                ctx=bpy.context.evaluated_depsgraph_get()
                old=frozen.data
                frozen.data=bpy.data.meshes.new_from_object(self.obj.evaluated_get(ctx),preserve_all_data_layers=True,depsgraph=ctx)
                assert len(frozen.data.materials) and frozen.data.attributes.get('knee_stretch')
                bpy.data.meshes.remove(old)
                shot(f'{name}_{f:03}','dance',(504,560),4,params)
            old=frozen.data
            bpy.data.objects.remove(frozen,do_unlink=True)
            bpy.data.meshes.remove(old)
            self.obj.hide_render=False

    def garments(self,tree,shell,kind,pipefaces,mode,f):
        from mathutils.bvhtree import BVHTree
        from collections import Counter
        if not kind:
            ctx=bpy.context.evaluated_depsgraph_get()
            self.garment=BVHTree.FromObject(self.outer,ctx)
            if not hasattr(self,'cloth_id'):
                mesh=self.outer.evaluated_get(ctx).data
                self.cloth_id=np.empty(len(mesh.polygons),'i')
                mesh.polygons.foreach_get('material_index',self.cloth_id)
            self.touch={j for j,k in self.garment.overlap(tree)}
            self.row['clothes_skin']=dict(Counter(self.parts[self.cloth_id[j]] for j in self.touch))
            self.row['clothes']=[]
        hit={j for j,k in self.garment.overlap(shell) if not kind or pipefaces[k]}
        self.row['clothes'].append(dict(faces=len(hit),extra=dict(Counter(self.parts[self.cloth_id[j]] for j in hit-self.touch))))

    def capture_pose(self,mode,frame,o,body,rest,outer,out):
        from surface_cache import extract
        frame_data=extract(mode,o,body,rest,outer)
        np.savez(out/f'{mode}{frame}.npz',**frame_data)
        return {'mode':mode,'frame':frame}
    def render_original(self,setup,recipes,shot,views,ground,ops):
        from cyrene_silk_oneclick.surface_contact import FrameFit
        import hashlib
        self.rendering=True
        self.refs={}
        ground.location.z=-.04
        views['dance']=((0,-.01,.582),(.145,-1,.115),1.395,2.8)
        allowed=[x for x in ['velvet','matte'] if x in self.options] or ['velvet','matte']
        frames=[int(x) for x in self.options if x.isdigit()] or range(1,self.count+1)
        for name,options in [('velvet',dict(toe='THONG',pipe=True)),('matte',{})]:
            if name not in allowed:continue
            self.pose(0)
            params=setup(**recipes[name],**options)
            params.update(heels_hidden=True,ik=self.info['ik'],vmd=self.info['vmd_sha'],original=True)
            assert self.rest.hide_render and not self.outer.hide_render
            mode=params['toe']
            self.pose(0)
            assert not self.info.get('clearance') and not self.rig.animation_data
            from cyrene_silk_oneclick.surface_contact import extract
            base=extract(mode,self.obj,self.body,self.rest,self.outer)
            ref=base['s'][~base['pipe']]
            pick=~base['pipe']
            faces=base['st'][pick[base['st']].all(1)]
            e=np.unique(np.sort(np.concatenate([faces[:,:2],faces[:,1:],faces[:,::2]])),axis=0)
            e=(np.cumsum(pick)-1)[e]
            ln=np.linalg.norm(ref[e[:,0]]-ref[e[:,1]],axis=1)
            foot=(ref[:,2]<.13)&(ref[:,1]<.04)&(base['sdf'][pick]<.0002)
            fe=foot[e].all(1)&(ln>.00045)
            assert fe.sum()>5
            knees=[]
            for side in '左右':
                ctr=np.asarray(self.rig.pose.bones[side+'ひざD'].head)
                zone=np.linalg.norm(ref-ctr,axis=1)<.119
                knees.append((zone,zone[e].all(1)&(ln>.0005)))
            session=FrameFit(self.obj,self.body,self.rest,self.outer)
            try:
                for f in frames:
                    self.pose(f)
                    d,report=session.prepare(mode)
                    q=d['s'][~d['pipe']]
                    assert len(q)==len(ref) and np.isfinite(q).all()
                    lengths=np.linalg.norm(q[e[:,0]]-q[e[:,1]],axis=1)
                    ratio=lengths/np.maximum(ln,1e-10)
                    k=[]
                    for zone,ke in knees:
                        attr=d['strain'][~d['pipe']][zone]
                        k.append(dict(edge=np.percentile(ratio[ke],[1,50,99]).tolist(),stretch=np.percentile(attr,[1,50,95,100]).tolist()))
                    raw=self.info['frames'][f-1]
                    record=dict(frame=f,mode=mode,angles=raw['angles'],knees=k,edge_ratio=np.percentile(ratio[fe],[0,1,50,99,100]).tolist(),
                        edges=int(fe.sum()),foot_min=float(d['b'][:,2].min()),pressure=self.pressure,
                        matrices=hashlib.sha256(self.mat[f-1].tobytes()).hexdigest(),**report)
                    with (self.out/'frames.jsonl').open('a',encoding='utf8') as fp:print(json.dumps(record,ensure_ascii=False),file=fp)
                    if not report['ok']:print('REPAIR',mode,f,report,flush=True)
                    if not report['ok'] and 'debug' not in self.options:
                        np.savez(self.out/f'{mode}{f}.npz',**d)
                        continue
                    shot(f'{name}_{f:03}','dance',(504,560),4,params)
            finally:session.close()

