"""Package review data separately from the original VMD and PMX files."""
from pathlib import Path
import csv,json,zipfile,sys,shutil,hashlib,os
from collections import Counter
from dance_review52 import R,F,N,names,data,sha
import numpy as np

def write_csv(name,header,rows):
    with (F/name).open('w',encoding='utf-8-sig',newline='') as stream:
        out=csv.writer(stream)
        out.writerow(header)
        out.writerows(rows)
def ranges(seq):
    vals=sorted(set(seq))
    groups=[]
    for f in vals:
        if not groups or f!=groups[-1][-1]+1:groups.append([])
        groups[-1].append(f)
    return '、'.join(str(g[0]) if len(g)==1 else str(g[0])+'–'+str(g[-1]) for g in groups) or '无'

def generate(package,versions):
    header=['角色','视频帧','VMD帧','材质','款式','左膝角度','右膝角度','左膝应变P95','右膝应变P95','左膝边长比P99','右膝边长比P99','左脚IK偏差mm','右脚IK偏差mm','袜面皮肤相交对数','锁边皮肤相交对数','鞋饰与袜层相交对数','鞋饰与皮肤相交对数','原模趾甲与皮肤相交对数','前掌边长比P01','前掌边长比P99','左估算带连接边数','右估算带连接边数','左估算带跨度mm','右估算带跨度mm','其他部件与皮肤相交面数','其他部件与袜层相交面数合计','仅袜层触及面合计','仅袜层触及部件','PNG SHA256']
    table=[]
    notes=[]
    files={}
    audit=[]
    report=[
        'RE Silk  |  VMD 动态校对  |  Blender 5.2.2',
        '',
        '使用方法',
        '按 Blender 版本选择对应 ZIP 安装，保留压缩包。4.0 系列尚未实机通过。先在独立腿部网格上生成闭趾袜体并启用姿态回贴。选中独立鞋饰，再把闭趾袜体设为活动对象，点击「MMD 动态贴合」，随后再切换人字夹趾。换回闭趾后再次点击可移除修正。原模型、舞蹈文件和用户安装没有被替换。',
        '',
        '测试对象为测试模型目录中的五个 PMX。每组使用同一段本地《大长腿小蛮腰》VMD，完整 0–226 帧，30 fps。未导入音频。',
        '第 1–227 帧对应原动作第 0–226 帧。用副本在第 3 到 21 帧对左足 IK 做平滑避让，最大沿模型前方 235 mm，未改原 VMD。这个处理属于测试动作适配，插件不会自动重写舞蹈。原动作高抬腿时两腿相穿，不能用本轮结果保证未调整的动作也通过。',
        'Blender 5.2.2 和 MMD Tools 计算双腿、双足尖 IK 及 PMX 全套刚体、关节，预热 20 帧，每帧 6 子步、15 次迭代。按原网格权重重放骨骼矩阵，在线性蒙皮下检查和渲染下肢。未覆盖面部表情、布料纤维模拟或所有其他动作。',
        'Cycles 优先试渲 OptiX，失败后使用 CUDA。PNG 为每侧 504×560，成片为 1080×772，H.264 NVENC，逐帧核对两侧画面与源 PNG。全程隐藏高跟鞋与独立鞋饰。脚型和腿部贴图自带的绑带痕迹保留。',
        '',
        '左侧为天鹅绒白丝 60D 和人字夹趾锁边，右侧为哑光肉丝 18D 闭趾。脚型完整时，夹趾以第二、第三趾之间为目标。分趾套环已删除。',
        '膝部应变取静止膝点周围 119 mm 内的 knee_stretch 属性第 95 百分位。曲线颜色表示角色的左膝和右膝。CSV 另列膝部边长与静止长度之比，用于发现过度拉长和折叠。应变是材质透肤驱动值，没有测量机械拉力。',
        '穿模检查以每帧三角网格相交为准，含袜面、实体锁边、脚部皮肤和独立鞋饰。露趾边界按透明过渡外沿 0.2 mm 裁切。零相交不等于有固定净间距，也不排除两帧之间发生碰撞。',
        '其他部件指手、头发、长裙、上身等其余 PMX 网格。先记录它们与腿部皮肤的接触，再列出只有袜层触及的面。这些面包括透明袜口上方的计算网格、原衣贴身处及接触区相邻三角形，需要结合画面判断。下列第几帧按视频从 1 开始编号。没有把这类接触计作鞋饰，也未强制推开原服装或手部。心的趾甲与皮肤本来就有重合，另列。心二阶段耳饰 Tail_EX.png 原文件缺失，位于验收取景之外。',
        '',
    ]
    for i,name in enumerate(names):
        folder=R/f'take{i}'
        meta=json.loads((R/'clearance'/f'rig{i}.json').read_text('utf8'))
        raw=json.loads((R/f'rig{i}.json').read_text('utf8'))
        assert raw['vmd_sha']==meta['vmd_sha'] and raw['sha256']==meta['sha256']
        source=data(folder/'images.jsonl')
        rows=data(folder/'frames.jsonl')
        assert len(source)==len(rows)==N*2
        movie=F/f'Model{i+1}.mp4'
        assert f'DECODED {i} 454 ' in (R/f'encode{i}.log').read_text('utf8') and sha(movie) in (R/f'encode{i}.log').read_text('utf8')
        files[movie.name]=sha(movie)
        assert all(s['heels_hidden'] and s['device'] in ('OPTIX','CUDA') for s in source)
        report.append(name+' 使用的渲染后端为 '+'、'.join(sorted({s['device'] for s in source})))
        angles=max(max(f['angles']) for f in meta['frames'])
        err=max(max(f['ik_mm']) for f in meta['frames'])
        report.append(f"{i+1}  {name}    {meta['bodies']} 个刚体，其中 {meta['active']} 个为动态。最大屈膝角 {angles:.2f}°，足部 IK 最大目标偏差 {err:.2f} mm。")
        summary=f'最大屈膝 {angles:.1f}°。两款各 227 帧，袜层与皮肤、独立鞋饰的三角相交均为 0。'
        if i in (1,2):
            note='原鞋内脚踝开口，缺少完整前掌和脚趾。夹带按真实边界估算，仅核对连接和变形，不能验收实际趾间位置。'
            report.append(note)
            summary=note+summary
        notes.append(summary)
        for j,(r,s) in enumerate(zip(rows,source)):
            k=j%N
            m=meta['frames'][k]
            a,b=r['knees']
            foot=r.get('edge_ratio',['']*5)
            (lc,ls),(rc,rs)=r.get('attachment',[('',''),('','')])
            other=sum((Counter(g['extra']) for g in r['clothes']),Counter())
            nails=sum(n for key,n in r['skin_parts'].items() if 'Nail' in key)
            contacts=[sum(r['hits'][0]),sum(r['hits'][1]),sum(g['pairs'] for g in r['contact']),r['shoe_skin']-nails]
            assert contacts==[0]*4 and s['frame']==r['frame']==k+1
            table.append([name,k+1,k,s['preset'],r['mode'],*m['angles'],a['stretch'][2],b['stretch'][2],a['edge'][2],b['edge'][2],*m['ik_mm'],*contacts,nails,foot[1],foot[3],lc,rc,ls,rs,sum(r['clothes_skin'].values()),sum(c['faces'] for c in r['clothes']),sum(other.values()),' / '.join(sorted(other)),s['sha256']])
        for label,part in [('白丝',rows[:N]),('肉丝',rows[N:])]:
            only=[r['frame'] for r in part if any(g['extra'] for g in r['clothes'])]
            skin=[r['frame'] for r in part if r['clothes_skin']]
            high=max(max(k['stretch'][2] for k in r['knees']) for r in part)
            report.append(f'{label}  膝部应变 P95 峰值 {high:.3f}。其他部件接触皮肤 {len(skin)} 帧。另有仅触及袜层的面，出现在第 {ranges(only)} 帧。' if only else f'{label}  膝部应变 P95 峰值 {high:.3f}。其他部件接触皮肤 {len(skin)} 帧，无额外接触面。')
        report.append('')
        audit.append(dict(name=name,pmx=meta['sha256'],vmd=meta['vmd_sha'],rigid=meta['bodies'],dynamic=meta['active'],world_constraints=meta['constraints'],ik_targets=meta['ik'],adjustment=meta['clearance'],source_pose=raw['frames'],corrected_pose=meta['frames'],render_package=source[0]['package'],presets=[source[0]['inputs'],source[N]['inputs']],frames=rows))
    write_csv('frames.csv',header,table)
    write_csv('versions.csv',['版本','安装','保存重开','守岸人五帧两款','插件包 SHA256','说明'],versions)
    report+=['跨版本检查使用守岸人的第 1、14、17、88、227 帧，回放 5.2 计算出的骨骼矩阵。另做安装、保存重开、切换和移除修正检查，详见 versions.csv。完整五模型舞蹈和 GPU 视频只在 5.2.2 执行。','',
        '本轮 5.2 完整渲染使用的包为 '+audit[0]['render_package']+'。最终候选包补了旧版接口兼容、足部回贴及鞋底修正。5.2 的动态修正参数、材质及渲染版本记录保留在 audit.json。']
    (F/'report.txt').write_text('\n'.join(report),'utf-8-sig')
    (F/'audit.json').write_text(json.dumps(audit,ensure_ascii=False),'utf8')
    text=(R/'player.tpl').read_text('utf-8-sig').replace('@NOTES@',json.dumps(notes,ensure_ascii=False)).replace('@TABS@',''.join('<button>'+n+'</button>' for n in names))
    (F/'index.html').write_text(text,'utf8')
    (R/'verify.js').write_text(text.split('<script>')[1].split('</script>')[0],'utf8')
    for z in (R/package).glob('*.zip'):
        assert zipfile.ZipFile(z).testzip() is None
        shutil.copy2(z,F/z.name)
    (F/'sha256.txt').write_text(''.join(sha(f)+'  '+f.name+'\n' for f in sorted(F.glob('*')) if f.name!='sha256.txt'),'utf8')
    with zipfile.ZipFile(R/'RE_Silk_VMD.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for f in F.glob('*'):z.write(f,'Review/'+f.name)
    with zipfile.ZipFile(R/'RE_Silk_VMD.zip') as z:assert z.testzip() is None
    print('VERIFIED',len(table),len(files),len(versions),flush=True)
if __name__=='__main__':
    generate(sys.argv[1],json.loads((R/'versions.json').read_text('utf-8-sig')))

