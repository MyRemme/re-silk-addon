<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RE Silk · 三点布光与原始 VMD 动态校对</title>
<style>
:root{color-scheme:dark;--line:#30434b;--soft:#b4c3cb;--a:#87e5da}
*{box-sizing:border-box}body{margin:0;background:#0a1118;color:#f5fafb;font:15px/1.65 "Microsoft YaHei UI",sans-serif}
main{max-width:1120px;padding:22px 20px 64px;margin:auto}header,nav,section{display:flex;align-items:center;flex-wrap:wrap;gap:10px}header{justify-content:space-between}
h1{font-size:24px;letter-spacing:.04em;margin:0}h1 span{color:var(--a);margin-right:12px;font-size:18px}a{color:var(--a);text-underline-offset:4px}nav{margin:18px 0 10px}
button{font:inherit;color:inherit;background:#142530;border:1px solid var(--line);padding:.34em .9em;border-radius:5px;cursor:pointer}
button[aria-pressed=true],button:hover{background:var(--a);color:#0d2228}video{display:block;width:100%;height:auto;max-height:72vh;background:#101922}
section{margin:12px 0}#now{margin-left:auto;font-variant-numeric:tabular-nums}
#note{border-left:3px solid var(--a);padding:3px 12px;margin:16px 0;color:#e7f4f2}p,details{color:var(--soft)}summary{cursor:pointer;color:white}small{font-size:13px;color:var(--soft)}
</style><main><header><h1><span>RE SILK</span>原始 VMD 动态校对</h1><div><a href="report.txt">校对说明</a>　<a href="frames.csv">逐帧数据</a>　<a href="versions.csv">版本测试</a></div></header>
<nav>@TABS@</nav>
<video id="v" controls muted preload="auto" playsinline width="1080" height="772" src="Model1.mp4"></video>
<section><button id="prev">上一帧</button><button id="next">下一帧</button>
<button data-f="11">衣摆 · 11</button><button data-f="14">深屈膝 · 14</button><button data-f="17">交叉步 · 17</button><button data-f="88">转身 · 88</button><button data-f="102">内衬 · 102</button><button id="speed">慢放 0.25×</button><a id="full" href="Model1.mp4">打开视频</a><small id="now"></small></section>
<div id="note"></div>
<p>三点布光取自 test_scene　主光 58 W　补光 18 W　轮廓光 46 W　·　AgX Punchy　−0.1 EV</p>
<p>仅丝袜使用插件材质。皮肤、服装、指甲及配饰沿用各自的 PMX 默认材质。<a href="materials.csv">查看材质与底图清单</a></p>
<details open><summary>如何读图</summary><p>左右为同一模型、同一原始动作和灯光。左侧为天鹅绒白丝 60D 人字夹趾，右侧为哑光肉丝 18D 闭趾。按方向键逐帧检查，切换模型时保留帧位置。下方曲线按模型自身的左右膝分色，显示驱动材质的应变属性第 95 百分位，不能换算成张力牛顿值。</p><p>VMD 第 0 至 226 帧对应视频第 1 至 227 帧。双腿交叉时插件对局部网格进行接触修正，骨骼未偏移。鞋和脚饰仅在渲染中隐藏。<a href="recheck.csv">查看旧清单逐项复核</a> · <a href="manifest.json">查看文件校验记录</a></p></details>
</main><script>
const by=id=>document.getElementById(id),v=by('v'),tabs=[...document.querySelectorAll('nav button')],notes=@NOTES@;
function frame(){return Math.max(1,Math.min(227,Math.floor(v.currentTime*30+.0001)+1))}
function step(f){v.pause();v.currentTime=(Math.max(1,Math.min(227,f))-.5)/30}
function pick(i){const f=frame(); v.pause();tabs.forEach((t,k)=>t.setAttribute('aria-pressed',i===k));by('note').textContent=notes[i];by('speed').textContent='慢放 0.25×';v.onloadedmetadata=()=>{v.playbackRate=1;step(f)};v.src=by('full').href='Model'+(i+1)+'.mp4'}
tabs.forEach((t,i)=>t.onclick=()=>pick(i));pick(0);
by('prev').onclick=()=>step(frame()-1);by('next').onclick=()=>step(frame()+1);
document.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>step(+b.dataset.f));
by('speed').onclick=()=>{v.playbackRate=v.playbackRate===1?.25:1;by('speed').textContent=v.playbackRate===1?'慢放 0.25×':'恢复 1×';v.play()};
v.ontimeupdate=()=>by('now').textContent=frame()+' / 227';
window.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();step(frame()+(e.key==='ArrowRight'?1:-1))}});
</script></html>
