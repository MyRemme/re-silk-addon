"""Collect a completed four-model run into an offline, portable review page."""
import base64
import json
from pathlib import Path
import sys


def image_url(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def report(run):
    labels = {
        "BLACK_60D": "黑丝 60D", "WHITE_15D": "白丝 15D", "WHITE_60D": "天鹅绒白 60D",
        "MATTE_FLESH": "哑光肉丝", "FISHNET": "渔网", "PEARL_BLACK": "珠光黑",
        "PEARL_FLESH": "珠光肉", "OIL_BLACK": "马油黑", "OIL_FLESH": "马油肉",
        "HEATMAP": "曲率热力图", "SNAG": "轻微勾丝", "LADDER": "经典抽丝",
        "SLASH": "横向连裂", "RIP_START": "撕裂 0%", "RIP_EARLY": "撕裂 30%", "RIP_MID": "撕裂 65%",
        "RIP": "重度撕裂", "RIP_SEED": "重度撕裂 · 种子 7", "RESTORED": "清除破损",
        "WADE": "涉水", "RAIN": "雨淋", "SPLASH": "湿斑", "SWEAT": "汗渍",
    }
    data = {}
    for engine in ("CYCLES", "EEVEE"):
        folder = run / engine
        if not folder.exists():
            continue
        rows = (folder / "results.jsonl").read_text(encoding="utf8").splitlines()
        if "PASS FOUR " + engine not in (folder / "test.log").read_text(encoding="utf8", errors="replace"):
            raise ValueError(f"Incomplete {engine} run")
        for line in rows:
            row = json.loads(line)
            tag = row["tag"]
            if tag.startswith("SLASH_"):
                labels[tag] = labels[tag.removeprefix("SLASH_")] + " · 横向连裂"
            row["models"] = [name.split("_")[0].replace(" R18", "") for name in row["models"]]
            row["url"] = image_url(folder / (tag + ".png"))
            if (folder / f"{tag}_1.png").exists():
                row["details"] = [image_url(folder / f"{tag}_{i}.png") for i in range(1, 5)]
            data.setdefault(tag, {})[engine] = row
    assert data and all(set(pair) == set(data["RIP"]) for pair in data.values())
    frames = sorted((run / 'CYCLES' / 'progress').glob('???.png'))
    if frames:
        assert [p.stem for p in frames] == [f'{i:03}' for i in range(1, 38)]
        data['SLASH']['CYCLES']['frames'] = [image_url(path) for path in frames]
    payload = json.dumps([labels, data], ensure_ascii=False).replace("</", "<\\/")
    (run / "review.html").write_text(PAGE.replace("/*DATA*/", payload), encoding="utf8")


PAGE = """<!doctype html><html lang=zh-CN><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>RE Silk · 四模型材质实测</title>
<style>
*{box-sizing:border-box} body{margin:auto;padding:28px 4vw;max-width:1600px;background:#151719;color:#f7f4ef;font:15px/1.6 "Microsoft YaHei",sans-serif}
header,nav,.labels,footer{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header,footer{justify-content:space-between}h1{font-size:24px;margin:0}b{font:600 12px monospace;letter-spacing:2px;color:#bce0cc}
p,footer{color:#b3babc}nav{margin:16px 0}button{cursor:pointer;border:1px solid #45484a;border-radius:6px;background:#222528;color:inherit;padding:7px 12px;font:inherit}
button.on{background:#bce0cc;color:#17251f;border-color:transparent}
.labels{background:#26292d;padding:9px 0;border-radius:8px 8px 0 0}
.labels span{flex:1;text-align:center}img{width:100%;display:block;cursor:zoom-in}figure{margin:0 0 20px}figcaption{padding-top:7px;color:#bce0cc}
footer{font-size:13px;border-top:1px solid #393b3f;padding:14px 0}
.details{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:12px}
.details figure{margin:0}.details figcaption{padding:6px 0}
.sequence{max-width:880px;margin:10px auto 30px}.sequence input{width:100%;accent-color:#bce0cc}
</style>
<header><h1>四模型材质实测</h1><b>RE SILK &nbsp; / &nbsp; BLENDER 5.2</b></header>
<p>使用工程里的腿部网格和统一衬底。千咲大腿、脚踝及卡提希娅脚踝的横向空隙来自原网格。破损全景从背面拍摄，模型顺序随镜头调整。近景按心、千咲、卡提希娅、祀排列。</p>
<nav id="cases"></nav><nav id="modes"></nav><main></main>
<footer>点击图像查看原尺寸。左右方向键切换预设。<span>丝袜测试-1.blend</span></footer>
<script>
const [names,shots]=/*DATA*/;
let tag=location.hash==='#progress'&&shots.SLASH?.CYCLES?.frames?'SLASH':'RIP',mode=Object.keys(shots.RIP)[0];
const keys=Object.keys(shots);
function buttons(id,items,value,change){
  const area=document.getElementById(id);area.replaceChildren();
  for(const [key,label] of items){
    const b=document.createElement('button');b.textContent=label;b.classList.toggle('on',key===value);
    b.onclick=()=>{change(key);render()};area.append(b)
  }
}
function render(){
  buttons('cases',keys.map(k=>[k,names[k]||k]),tag,k=>tag=k);
  const modes=Object.keys(shots[tag]).map(k=>[k,k==='CYCLES'?'Cycles · '+shots[tag][k].device:k]);
  if(modes.length>1)modes.push(['both','上下对照']);
  if(shots.SLASH?.CYCLES?.frames)modes.push(['progress','祀 · 37 帧撕裂']);
  buttons('modes',modes,mode,k=>{if(k==='progress'){tag='SLASH';mode='CYCLES'}else{mode=k}});
  const main=document.querySelector('main');main.replaceChildren();
  for(const [engine,item] of Object.entries(shots[tag])){
    if(mode!=='both'&&mode!==engine)continue;
    const f=document.createElement('figure'),labels=document.createElement('div');
    labels.className='labels';
    for(const name of item.models){const s=document.createElement('span');s.textContent=name;labels.append(s)}
    const img=new Image();img.src=item.url;img.alt=names[tag]+' '+engine;
    function zoom(){const w=window.open();if(w){w.document.body.style='margin:0;background:#151719';w.document.body.append(this.cloneNode())}}
    img.onclick=zoom;
    const c=document.createElement('figcaption');c.textContent=img.alt+(item.device===engine?'':' · '+item.device);
    if(item.frames){
      const seq=document.createElement('figure'),frame=new Image(),slider=document.createElement('input'),label=document.createElement('figcaption');
      seq.className='sequence';slider.type='range';slider.min=1;slider.max=item.frames.length;slider.value=slider.max;
      slider.setAttribute('aria-label','撕裂帧号');frame.onclick=zoom;
      slider.oninput=()=>{frame.src=item.frames[slider.value-1];label.textContent=frame.alt='祀 · 横向连裂 · 第 '+slider.value+' / '+slider.max+' 帧 · 拖动查看进度'};
      slider.oninput();seq.append(frame,slider,label);main.append(seq)
    }
    if(item.details){
      const grid=document.createElement('section');grid.className='details';
      item.details.forEach((url,i)=>{
        const tile=document.createElement('figure'),label=document.createElement('figcaption'),detail=new Image();
        label.textContent=['心','千咲','卡提希娅','祀'][i]+' · '+names[tag]+' · '+engine+(tag==='BLACK_60D'?' · 曝光 +1.5 EV':'');
        detail.alt=label.textContent;detail.src=url;detail.onclick=zoom;tile.append(label,detail);grid.append(tile)
      });
      main.append(grid)
    }
    f.append(labels,img,c);main.append(f)
  }
}
document.onkeydown=e=>{if(e.target.type!=='range'&&['ArrowLeft','ArrowRight'].includes(e.key)){tag=keys[(keys.indexOf(tag)+(e.key==='ArrowRight'?1:-1)+keys.length)%keys.length];render()}};
render()
</script></html>"""


if __name__ == "__main__":
    report(Path(sys.argv[1]))
