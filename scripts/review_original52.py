"""Check matching Cycles PNG sequences, compose a labelled GPU review reel and verify every decoded frame."""
import csv,hashlib,json,subprocess,sys,os
from pathlib import Path
from functools import lru_cache
import numpy as np
from PIL import Image,ImageDraw,ImageFont
R=Path(__file__).resolve().parents[1]/'handoff_assets/renders/v24_rework/dance52/original'
STUDIO=os.getenv('RE_STUDIO_BATCH','')
F=R/('StudioReview' if STUDIO else 'Review')
RESULTS=R/STUDIO if STUDIO else R
RESULTS.mkdir(exist_ok=True)
F.mkdir(exist_ok=True)
N=227
names=['守岸人','新版 · 合并','新版 · 身体','心 · 一阶段','心 · 二阶段']
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def data(f):
    return [json.loads(x) for x in f.read_text('utf8').splitlines() if x.endswith('}')]
@lru_cache(None)
def font(sz,bold=False):
    return ImageFont.truetype('C:/Windows/Fonts/'+('msyhbd.ttc' if bold else 'msyh.ttc'),sz)
def draw(i,folder,rows,old=False):
    navy='#101922';gray='#9eafc0';ice='#7fdfdc';sand='#fbc49b'
    marks=R/f'panels{i}'
    marks.mkdir(exist_ok=True)
    base=Image.new('RGB',(1080,772),navy)
    d=ImageDraw.Draw(base)
    def txt(x,y,val,size,c='white',bold=False):
        d.text((x,y),str(val),fill=c,font=font(size,bold),anchor='lm')
    txt(24,31,names[i],24,'white',True)
    txt(249,32,'VMD   /   30 fps     ·     Cycles GPU     ·     三点布光' if STUDIO else 'VMD    /    30 fps     ·     Blender 5.2.2     ·     Cycles GPU',15,gray)
    d.line((24,58,1056,58),fill='#354250',width=1)
    for x,c,title in [(24,ice,'天鹅绒白丝     60D    /    人字夹趾'),(552,sand,'哑光肉丝     18D    /    闭趾')]:
        d.rectangle((x,78,x+4,97),fill=c)
        txt(x+18,86,title,20,c,True)
    for x,di in [(24,0),(552,1)]:
        y=749
        d.line((x+244,y,x+504,y),fill='#44505a')
        for side,c in enumerate((ice,sand)):
            vals=[r['knees'][side]['stretch'][2] for r in rows[di*N:(di+1)*N]]
            d.line([(x+244+round(k*260/(N-1)),y-round(48*min(1.,v))) for k,v in enumerate(vals)],fill=c,width=2)
        txt(x,702,'膝部应变   P95',16,gray)
        txt(x+370,87,'原始 VMD  ·  未改动',14,gray)
    for k in range(N):
        panel=base.copy()
        d=ImageDraw.Draw(panel)
        txt(880,31,'帧   %03d   /   227'%(k+1),19)
        for x,di in [(24,0),(552,1)]:
            r=rows[k+N*di]
            for side,c in enumerate((ice,sand)):
                txt(x+side*113,736,'左右'[side]+'  %.3f'%r['knees'][side]['stretch'][2],18,c,True)
            xx=x+244+round(k*260/(N-1))
            d.line((xx,697,xx,753),fill='#f5faff',width=1)
        txt(669,32,'左膝 %.0f°    右膝 %.0f°'%tuple(rows[k]['angles']),16)
        d.rectangle((24,674,1056,675),fill='#324554')
        panel.save(marks/('%03d.png'%(k+1)),compress_level=1)
    return marks

def join_batches(i, batches):
    """Match images to their own contact pass. Preserve interrupted source folders."""
    import shutil
    records={}
    matrices={}
    for batch in batches:
        source=R/batch
        poses=data(source/'frames.jsonl')
        lookup={(r['mode'],r['frame']):r for r in poses}
        assert len(lookup)==len(poses),batch
        for key,r in lookup.items():
            assert matrices.setdefault(key,r['matrices'])==r['matrices'],key
        seen=set()
        for s in data(source/'images.jsonl'):
            key=s['toe'],s['frame']
            assert key not in seen and s['model_id']==i and lookup[key]['ok'],key
            seen.add(key)
            filename=('velvet' if key[0]=='THONG' else 'matte')+f'_{key[1]:03}.png'
            assert s['file']==filename
            records[key]=lookup[key],s,source/filename
    keys=[(mode,f) for mode in ('THONG','OFF') for f in range(1,N+1)]
    assert set(records)==set(keys),set(keys)-set(records)
    dest=R/f'joined{i}'
    dest.mkdir(exist_ok=True)
    for key in keys:
        _,s,path=records[key]
        assert sha(path)==s['sha256'],path
        out=dest/path.name
        if not out.exists() or sha(out)!=s['sha256']:
            shutil.copyfile(path,out)
    for col,kind in enumerate(('frames','images')):
        with (dest/(kind+'.jsonl')).open('w',encoding='utf8') as stream:
            for key in keys:print(json.dumps(records[key][col],ensure_ascii=False),file=stream)
    return dest

def check(i,folder):
    rows=data(folder/'frames.jsonl')
    shots=data(folder/'images.jsonl')
    meta=json.loads((R/f'rig{i}.json').read_text('utf8'))
    motion=np.load(R/f'rig{i}.npz')
    assert len(rows)==len(shots)==2*N and meta['ik']==4 and meta['active']>0 and meta['clearance'] is None
    assert motion['xyz'].shape==(N,meta['active'],3) and np.isfinite(motion['xyz']).all() and np.isfinite(motion['mat']).all()
    assert motion['mat'].shape[0]==N and np.linalg.norm(np.diff(motion['xyz'],axis=0),axis=2).max(axis=1).min()>0
    if STUDIO:
        expect={sha(next((R/os.environ['RE_STUDIO_PACKAGE']).glob('*4.2_5.x.zip')))}
        log=(R/(STUDIO+str(i)+'.log')).read_text('utf8',errors='replace')
        assert 'RENDER DONE' in log and 'GPU probe OPTIX' in log
        assert "'CPU', False" in log and "'CPU', True" not in log
        if shots[0]['device']=='CUDA':
            assert log.index('GPU test failed OPTIX') < log.index('GPU probe CUDA') < log.index('DEVICE GPU CUDA')
    else:
        expect={sha(next((R/'pkg14').glob('*4.2_5.x.zip')))}
        for extra in (R/'approved-packs.txt').read_text('utf8').splitlines() if (R/'approved-packs.txt').exists() else []:
            expect.add(sha(next((R/extra).glob('*4.2_5.x.zip'))))
    assert meta['sha256']==sha(Path(shots[0]['target']))
    mat=motion['mat']
    vmd_root = Path(os.environ.get('RE_VMD_DIR', 'D:/工程文件/Blender/10-6'))
    vmd=next(vmd_root.rglob(meta['motion']))
    assert sha(vmd)==meta['vmd_sha']=='9bf1c53e08204f35787a0529948a990d89d34c0ce9da4ea01b697aa190f7a94a'
    hashes=set()
    flag=[]
    for j,(r,s) in enumerate(zip(rows,shots)):
        k=j%N+1
        assert k==s['frame']==r['frame'] and s['model_id']==i
        assert s['package'] in expect and s['source_sha256']==meta['sha256'] and s['vmd']==meta['vmd_sha']
        assert s['version']==[5,2,2] and s['engine']=='CYCLES' and s['device'] in ('CUDA','OPTIX') and s['heels_hidden']
        assert s['preset']==('WHITE_60D' if j<N else 'MATTE_FLESH') and s['toe']==r['mode']==('THONG' if j<N else 'OFF')
        assert s['file']==('velvet' if j<N else 'matte')+('_%03d.png'%k)
        assert s['denier']==(60 if j<N else 18),s['denier']
        assert s['camera']==shots[0]['camera'] and s['inputs']==shots[(j//N)*N]['inputs']
        if STUDIO:
            assert s['lighting']=='test_scene_three_point' and s['rig']==shots[0]['rig']
            assert [(ob[0],ob[3]) for ob in s['rig']]==[('Key_Light',58),('Fill_Light',18),('Rim_Light',46)]
            assert s['transform']=='AgX' and s['look']=='AgX - Punchy' and abs(s['exposure']+.1)<1e-6
            assert s['device']==shots[0]['device'] and s['samples']==4
        assert s['sha256']==sha(folder/s['file'])
        hashes.add(s['sha256'])
        assert r['angles']==meta['frames'][k-1]['angles']
        with Image.open(folder/s['file']) as im:
            assert im.size==(504,560) and im.mode=='RGB'
            a=np.array(im)
            assert a.std()>8 and not ((a[:,:,0]>212)&(a[:,:,1]<50)&(a[:,:,2]>210)).any()
        if j<N:
            assert r['edges']>5 and r['edge_ratio'][0]>0 and np.isfinite(r['edge_ratio']).all()
            assert len(r['contact'])==2 and s['pipe']
        for q in r['knees']:
            assert q['stretch'] and np.isfinite(q['stretch']+q['edge']).all()
        assert s['original'] and s['ik']==4 and meta['frames'][k-1]['vmd']==k-1
        assert hashlib.sha256(mat[k-1].tobytes()).hexdigest()==r['matrices']
        if not r['ok'] or r['shoe_skin'] or r.get('new_skin',0) or any(any(row[:4]) for row in r['contact']):
            flag.append((k,r['mode'],r['contact']))
    print('CHECK',i,len(rows),len(hashes),len(flag),flag[:12],flush=True)
    if flag:raise ValueError('inspect contact before encoding')
    assert len(hashes)==2*N
    (RESULTS/f'verified{i}.json').write_text(json.dumps([rows,shots],ensure_ascii=False),encoding='utf8')
    return rows,meta,shots

def video(i,folder,marks):
    out=F/f'Model{i+1}.mp4'
    import imageio_ffmpeg
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-loglevel','error','-nostdin','-y','-filter_complex_threads','1']
    for pat in [marks/'%03d.png',folder/'velvet_%03d.png',folder/'matte_%03d.png']:
        cmd+=['-threads','1','-framerate','30','-start_number','1','-i',str(pat)]
    cmd+=['-filter_complex','[0][1]overlay=24:114:format=rgb[a];[a][2]overlay=552:114:format=rgb,scale=out_color_matrix=bt709,format=yuv420p','-c:v','h264_nvenc','-preset','p5','-rc','constqp','-qp','14','-g','30','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart','-frames:v',str(N),str(out)]
    subprocess.run(cmd,check=True)
    verify(i,out,folder)
def verify(i,out,folder):
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-of','json','-show_streams',str(out)]))['streams'][0]
    assert (info['width'],info['height'],info['avg_frame_rate'],int(info['nb_frames']))==(1080,772,'30/1',N)
    proc=subprocess.Popen(['ffmpeg','-threads','2','-v','error','-i',str(out),'-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'],stdout=subprocess.PIPE)
    diffs=[]
    for f in range(1,N+1):
        raw=np.frombuffer(proc.stdout.read(1080*772*3),np.uint8).reshape(772,1080,3)
        for name,x in [('velvet',24),('matte',552)]:
            with Image.open(folder/f'{name}_{f:03}.png') as img:
                diffs.append(float(np.abs(np.asarray(img,dtype='i2')-raw[114:674,x:x+504]).mean()))
    assert not proc.stdout.read(1) and proc.wait()==0
    assert max(diffs)<6,max(diffs)
    (RESULTS/f'decoded{i}.json').write_text(json.dumps(dict(file=out.name,sha256=sha(out),errors=diffs)),encoding='utf8')
    print('DECODED',i,len(diffs),round(max(diffs),3),sha(out),flush=True)
if __name__=='__main__':
    for arg in sys.argv[1:]:
        number,*batches=arg.split(',')
        i=int(number)
        folder=R/((STUDIO or 'final')+str(i))
        if not batches and (folder/'remakes.json').exists():
            batches=json.loads((folder/'remakes.json').read_text('utf8'))
        if batches:folder=join_batches(i,[folder.name,*batches])
        rows,meta,shots=check(i,folder)
        video(i,folder,draw(i,folder,rows))

