"""Check matching Cycles PNG sequences, compose a labelled GPU review reel and verify every decoded frame."""
import csv,hashlib,json,subprocess,sys,os
from pathlib import Path
from functools import lru_cache
import numpy as np
from PIL import Image,ImageDraw,ImageFont
R=Path(__file__).resolve().parents[1]/'handoff_assets/renders/v24_rework/dance52'
F=R/'Review'
F.mkdir(exist_ok=True)
N=227
names=['守岸人','绯雪 · 一阶段','绯雪 · 二阶段','心 · 一阶段','心 · 二阶段']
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
    txt(249,32,'VMD    /    30 fps     ·     Blender 5.2.2     ·     Cycles GPU',15,gray)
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
        if i in (1,2):txt(x+365,87,'原模缺趾 · 估算带' if di==0 else '原模脚踝开口',15,gray)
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
        if i in (1,2):
            d.rectangle((24,674,1056,675),fill=sand)
        panel.save(marks/('%03d.png'%(k+1)),compress_level=1)
    return marks

def check(i,folder):
    rows=data(folder/'frames.jsonl')
    shots=data(folder/'images.jsonl')
    meta=json.loads((R/'clearance'/f'rig{i}.json').read_text('utf8'))
    motion=np.load(R/'clearance'/f'rig{i}.npz')
    assert len(rows)==len(shots)==2*N and meta['ik']==4 and meta['active']>600
    assert motion['xyz'].shape==(N,meta['active'],3) and np.isfinite(motion['xyz']).all() and np.isfinite(motion['mat']).all()
    assert motion['mat'].shape[0]==N and np.linalg.norm(np.diff(motion['xyz'],axis=0),axis=2).max(axis=1).min()>0
    archive=next((R/'pkg4').glob('*4.2_5.x.zip'))
    expect=sha(archive)
    assert meta['sha256']==sha(Path(shots[0]['target']))
    hashes=set()
    flag=[]
    for j,(r,s) in enumerate(zip(rows,shots)):
        k=j%N+1
        assert k==s['frame']==r['frame'] and s['model_id']==i
        assert s['package']==expect and s['source_sha256']==meta['sha256'] and s['vmd']==meta['vmd_sha']
        assert s['version']==[5,2,2] and s['engine']=='CYCLES' and s['device'] in ('CUDA','OPTIX') and s['heels_hidden']
        assert s['preset']==('WHITE_60D' if j<N else 'MATTE_FLESH') and s['toe']==r['mode']==('THONG' if j<N else 'OFF')
        assert s['file']==('velvet' if j<N else 'matte')+('_%03d.png'%k)
        assert s['denier']==(60 if j<N else 18),s['denier']
        assert s['camera']==shots[0]['camera'] and s['inputs']==shots[(j//N)*N]['inputs']
        assert s['sha256']==sha(folder/s['file'])
        hashes.add(s['sha256'])
        assert r['angles']==meta['frames'][k-1]['angles']
        with Image.open(folder/s['file']) as im:
            assert im.size==(504,560) and im.mode=='RGB'
            a=np.array(im)
            assert a.std()>8 and not ((a[:,:,0]>212)&(a[:,:,1]<50)&(a[:,:,2]>210)).any()
        if j<N:
            assert r['edges']>5 and r['edge_ratio'][0]>0 and np.isfinite(r['edge_ratio']).all()
            if i in (1,2):assert all(n==12 and span>20 for n,span in r['attachment'])
        for q in r['knees']:
            assert q['stretch'] and np.isfinite(q['stretch']+q['edge']).all()
        hits=sum(map(sum,r['hits']))
        shoes=sum(v for n,v in r['skin_parts'].items() if 'Nail' not in n)
        worn=sum(h['pairs'] for h in r['contact'])
        if hits+shoes+worn:flag.append((j//N,k,hits,shoes,worn))
    print('CHECK',i,len(rows),len(hashes),len(flag),flag[:12],flush=True)
    if flag:raise ValueError('inspect contact before encoding')
    assert len(hashes)==2*N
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
    print('DECODED',i,len(diffs),round(max(diffs),3),sha(out),flush=True)
if __name__=='__main__':
    for arg in sys.argv[1:]:
        i=int(arg)
        folder=R/f'take{i}'
        rows,meta,shots=check(i,folder)
        video(i,folder,draw(i,folder,rows))

