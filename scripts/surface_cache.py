import bpy,numpy as np

def values(mesh,name,field,n=1):
    result=np.empty((len(mesh.vertices),n),'f')
    mesh.attributes[name].data.foreach_get(field,result.ravel())
    return result if n>1 else result[:,0]

def extract(mode,o,body,rest,outer):
    d={}
    ctx=bpy.context.evaluated_depsgraph_get()
    for k,ob in zip('sbwc',(o,body,rest,outer)):
        mesh=ob.evaluated_get(ctx).data
        v=np.empty((len(mesh.vertices),3),'f')
        mesh.vertices.foreach_get('co',v.ravel())
        mesh.calc_loop_triangles()
        t=np.empty((len(mesh.loop_triangles),3),'i')
        mesh.loop_triangles.foreach_get('vertices',t.ravel())
        d[k]=v; d[k+'t']=t
        if k!='c':
            d[k+'r']=values(mesh,'RE_RestXYZ','vector',3)
        if k in 'cw':
            mid=np.empty(len(t),'i')
            mesh.loop_triangles.foreach_get('material_index',mid)
            d[k+'m']=mid
            d[k+'names']=np.asarray([m.name if m else '' for m in mesh.materials])
        if k=='s':
            d['pipe']=values(mesh,'RE_Hem_Data','vector',3)[:,1]>.25 if mode=='THONG' else np.zeros(len(v),bool)
            d['sdf']=values(mesh,'RE_Cutout_SDF','color',4)[:,1] if mode=='THONG' else np.full(len(v),-1.,'f')
            d['height']=values(mesh,'stocking_h','value')
            d['strain']=values(mesh,'knee_stretch','value')
    return d
