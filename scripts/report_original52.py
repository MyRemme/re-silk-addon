"""Assemble only verified full-length comparisons from the original motion."""
import csv,json,sys,zipfile,shutil,hashlib,subprocess
from pathlib import Path
from review_original52 import R,F,sha,names,N,RESULTS,STUDIO
from pmx52_source import roster

def table(name,heads,rows):
    with (F/name).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(heads.split())
        w.writerows(rows)

def load(name):
    return json.loads((R/name).read_text('utf8'))

def collect(pkg,batches):
    packages=list((R/pkg).glob('*.zip'))
    assert len(packages)==2
    manifest={'packages':{p.name:sha(p) for p in packages},'models':[]}
    versions=[]
    versions_list='3.6.0 4.0.0 4.0.1 4.0.2 4.1.1 4.2.0 4.3.2 4.4.3 4.5.17 5.0.1 5.1.2 5.2.2 5.3.1'.split()
    for v in versions_list:
        run=next((b+v for b in batches if (R.parent/(b+v)/'motion.status').exists()),None)
        assert run,v
        box=R.parent/run
        for key,marker in [('startup','Blender '+v),('install','PASS INSTALL'),('motion','PASS COMPAT')]:
            log=(box/(key+'.log')).read_text('utf8',errors='replace')
            assert (box/(key+'.status')).read_text().strip()=='0' and marker in log,(run,key)
            if key=='install':
                check=next(line for line in log.splitlines() if line.startswith('ARCHIVE'))
                digest=check.split()[-1]
                assert digest in manifest['packages'].values(),check
        a=load(run+'/frames.json')
        assert len(a)==10 and [r['frame'] for r in a]==[1,14,17,88,227]*2
        versions.append([v,'通过','通过',len(a),'通过',digest])
    table('versions.csv','Blender 安装保存重开 两种材质 姿态检查次数 凉鞋切换和移除 压缩包SHA256',versions)
    register={}
    each=[]
    statistics=[]
    notes=[]
    materials=[]
    for i,name in enumerate(names):
        rows,shots=load(RESULTS/('verified%d.json'%i))
        video=load(RESULTS/('decoded%d.json'%i))
        meta=load('rig%d.json'%i)
        assert meta['sha256']==sha(roster(True)[i])
        assert len(rows)==len(shots)==len(video['errors'])==2*N
        assert sha(F/video['file'])==video['sha256'] and max(video['errors'])<6
        assert meta['clearance'] is None
        used=sorted(set(s['package'] for s in shots))
        assert len(used)==1 and used[0] in manifest['packages'].values()
        if STUDIO:
            assert all(s['lighting']=='test_scene_three_point' for s in shots)
            assert manifest.setdefault('lights',shots[0]['rig'])==shots[0]['rig']
            source=roster(True)[i].parent
            for slot in load(STUDIO+str(i)+'/pmx_materials.json'):
                relative=slot['texture']
                texture=source/relative if relative else None
                if texture and not texture.is_file():
                    assert i==4 and slot['name']=='Fur_Ear' and texture.name=='Tail_EX.png'
                materials.append([name,slot['slot'],slot['name'],slot['alpha'],relative,
                                  (sha(texture) if texture.is_file() else '原文件缺失') if texture else '无底图'])
        manifest['models'].append(dict(name=name,pmx=meta['model'],digest=meta['sha256'],video=video['file'],
            sha256=video['sha256'],max_decode_error=max(video['errors']),packages=used,
            bodies=meta['bodies'],dynamic=meta['active'],constraints=meta['constraints'],
            gpu=sorted(set(s['device'] for s in shots)),vmd=meta['motion'],motion_sha256=meta['vmd_sha']))
        for j,(r,s) in enumerate(zip(rows,shots)):
            k=r['frame']
            assert r['ok'] and not any(any(h[:4]) for h in r['contact'])
            assert not r['shoe_skin'] and not r.get('new_skin',0)
            total=[sum(h[x] for h in r['contact']) for x in range(5)]
            register[name,k,r['mode']]=(r,total)
            each.append([name,k,k-1,s['preset'],r['mode'],*r['angles'],*[q['stretch'][2] for q in r['knees']],
              *[q['edge'][2] for q in r['knees']],*meta['frames'][k-1]['ik_mm'],r['edges'],*r['edge_ratio'][1:4],
              r['pressure']['response_mm'],r['adjust_mm'],r.get('shoe_mm',0),r.get('cloth_mm',0),r['shoe_skin'],r['nail_skin'],
              r['base'],r.get('base_after',r['base']),r['extra_before'],*total,r['matrices'],s['package'],s['sha256']])
        peak=max(max(r['angles']) for r in rows)
        offset=max(r['pressure']['response_mm'] for r in rows)
        stretch=max(q['stretch'][2] for r in rows for q in r['knees'])
        total_affected=sum(bool(r['extra_before']) for r in rows)
        statistics.append(f"{name}　最大屈膝 {peak:.1f}°，膝部应变 P95 峰值 {stretch:.3f}，交叉步表面修正参数峰值 {offset:.1f} mm。{total_affected} 个材质帧需额外处理外衣接触。启用 {meta['active']} 个动态刚体。")
        note=['腿部原贴图自带鞋带纹样，已保留。','原模自带完整脚趾。与身体版共用足型，单独计算物理。','独立身体文件，使用原服装、配饰和趾甲材质。','保留原服装和趾甲，隐藏鞋饰。','保留原服装和趾甲。耳饰缺少的贴图在取景范围外。'][i]
        notes.append(f'{name}　最大屈膝 {peak:.1f}°。'+note)
    assert len(register)==len(each)==2270
    table('materials.csv','模型 PMX槽 材质名 默认透明度 底图相对路径 底图SHA256',materials)
    table('frames.csv','模型 视频帧 VMD帧 材质 露趾方式 左膝角 右膝角 左膝应变P95 右膝应变P95 左膝边长比P99 右膝边长比P99 左IK偏差mm 右IK偏差mm 前掌边数 边比P01 边比P50 边比P99 交叉步修正参数mm 袜层单次调整mm 鞋饰单次调整mm 外衣调整mm 鞋饰与皮肤 趾甲与皮肤 原服装与皮肤面数 修正后服装与皮肤面数 局部修正前新增服装面 袜层与皮肤 袜层与鞋饰 袜层与趾甲 袜层新增服装接触 袜层服装接触总计含原交叠 骨骼矩阵SHA256 插件SHA256 原图SHA256',each)
    checks=[]
    with (R/'previous.csv').open(encoding='utf-8-sig') as f:
        for old in csv.DictReader(f):
            key=(old['角色'],int(old['视频帧']),old['款式'])
            original=[*key,old['VMD帧'],old['仅袜层触及面合计'],old['仅袜层触及部件']]
            if key[0].startswith('绯雪'):
                checks.append([*original,'移出测试，不计通过','','',''])
            else:
                r,h=register[key]
                assert r['ok'] and h[3]==0
                checks.append([*original,'原始动作复核通过',r['extra_before'],h[3],r.get('cloth_mm',0)])
    assert len(checks)==156 and sum(row[6]=='原始动作复核通过' for row in checks)==48
    table('recheck.csv','原模型 视频帧 方式 VMD帧 旧记录接触面数 旧记录部件 结论 本次局部修正前新增面 本次修正后新增面 本次外衣调整mm',checks)
    (F/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf8')
    tpl=Path(__file__).with_name('original_player.tpl').read_text('utf8')
    tabs=''.join('<button>'+n+'</button>' for n in names)
    html=tpl.replace('@TABS@',tabs).replace('@NOTES@',json.dumps(notes,ensure_ascii=False))
    (F/'index.html').write_text(html,encoding='utf8')
    subprocess.run(['node','--check'],input=html.split('<script>')[1].split('</script>')[0].encode(),check=True)
    return statistics,packages,manifest

def package_studio(pkg,batches):
    assert STUDIO and pkg.isidentifier() and batches
    statistics,packages,manifest=collect(pkg,batches)
    for path in packages:
        shutil.copyfile(path,F/path.name)
    devices=sorted({backend for model in manifest['models'] for backend in model['gpu']})
    report=[
        'RE Silk 2.4.1 候选版　|　三点灯光与原始舞蹈逐帧校对', '',
        '先打开 index.html。左侧为天鹅绒白丝 60D 人字夹趾，右侧为哑光肉丝 18D 闭趾。每段 227 帧，30 fps，无音轨。',
        '灯光取自 test_scene 的 Key_Light、Fill_Light、Rim_Light 和 StudioWorld，功率分别为 58、18、46 W。省略 Side_Rim，关闭地面，使用 AgX Punchy 和 −0.1 EV。',
        'Blender 5.2.2 Cycles 每侧渲染 504 × 560，4 采样并降噪。先试渲 OptiX，实际使用 '+'、'.join(devices)+'，CPU 渲染设备关闭。合成后按帧解码并与两侧原图比对。',
        '5 份 PMX 采用同一份《大长腿小蛮腰》原始 VMD 第 0 至 226 帧。运行 IK 和刚体物理后回放骨骼矩阵。保留动作，插件修正求值后的表面。隐藏鞋饰并保留碰撞检测。新版合并和身体共用足型。',
        '用 MMD Tools 读取 PMX 默认材质，只有测试丝袜使用插件材质。materials.csv 列出导入的材质槽和底图，含未显示的可选项。保留原服装与配饰，未叠加可选袜层。守岸人原图绘有鞋带。心二阶段的耳饰缺少 Tail_EX.png，位于取景之外。',
        '',*statistics,'',
        '旧清单中守岸人和心两阶段的 48 条按模型、视频帧和款式复核。两版绯雪的 108 条按要求移出，未计入通过数。详见 recheck.csv。',
        '2,270 个材质帧中，检测到的袜面及锁边与皮肤、鞋饰和趾甲相交均为 0，未新增外衣接触。按外衣三角面编号区分原有重叠。原服装与皮肤、趾甲与皮肤仍有接合，详见 frames.csv。未做帧间连续碰撞检测。',
        '版本测试在隔离目录安装、保存、重开，并用守岸人两种材质各检查 5 个动作帧。详见 versions.csv。',
        '', '使用方法',
        '按 Blender 版本选择对应的插件 ZIP。先在独立腿部网格上生成闭趾袜体并开启姿态回贴。选中独立鞋饰，最后选中袜体，点击“MMD 动态贴合”。之后可切换露趾方式。',
        '“烘焙双腿接触修正”写入节点动画。独立外衣的精细修正通过“生成当前帧接触校对副本”执行。视频逐帧调用插件的同一求解器，普通播放不会逐帧生成校对副本。',
    ]
    (F/'report.txt').write_text(chr(10).join(report),encoding='utf-8-sig')
    files=[m['video'] for m in manifest['models']]+list(manifest['packages'])
    files+=['index.html','report.txt','manifest.json','versions.csv','recheck.csv','frames.csv','materials.csv']
    out=R/'RE_Silk_Studio.zip'
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for filename in files:z.write(F/filename,'RE_Silk_Studio/'+filename)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None and len(z.namelist())==len(files)
    print(*statistics,sep=chr(10))
    print(out,sha(out))

if __name__=='__main__':
    package_studio(sys.argv[1],sys.argv[2:])

