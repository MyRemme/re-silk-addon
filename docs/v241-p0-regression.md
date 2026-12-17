# V2.4.1 夹趾袜 P0 复测

2026-12-14　**开发候选，暂不发布。** 本轮以 [12 月 13 日复核回执](../handoff_assets/renders/v24_rework/dot-astra-66511/README.md) 为起点，处理人字夹趾的布面与锁边穿肤、旧工程升级和临时前掌遮罩。原场景、原始安装包、内置预设资产均保留。

## 验收结论

两个入口、各 9 个姿态、双脚共 36 组。全部存在穿过第一趾缝的共边布面路径。Blender BVH 和独立裁切后的三角形检测均未发现局部穿肤。**现有袜体的 18 组都存在锁边回折，整体验收仍失败。** [机器可读汇总](../handoff_assets/renders/v24_rework/p0-1214/combined2/validation_report.json)

| 入口 | 布面核心相交对数，原包 → 候选 | 锁边相交对数，原包 → 候选 | 候选锁边最小采样间隙 | 候选中心到零线最大距离 | 局部出现大于 90° 转角的组数 |
|---|---:|---:|---:|---:|---:|
| [从素体复制](../handoff_assets/renders/v24_rework/p0-1214/combined2/evidence/copy-THONG/poses.json) | 9 → 0 | 623 → 0 | 0.058 mm | 0.280 mm | [0 / 18](../handoff_assets/renders/v24_rework/p0-1214/combined2/evidence/copy-THONG/sections.json) |
| [现有袜体](../handoff_assets/renders/v24_rework/p0-1214/combined2/real-THONG/poses.json) | 0 → 0 | 5540 → 0 | 0.037 mm | 1.293 mm | [18 / 18](../handoff_assets/renders/v24_rework/p0-1214/combined2/real-THONG/sections.json) |

原包数据分别见 [复制入口](../handoff_assets/renders/v24_rework/p0-1214/baseline/copy-THONG/poses.json) 和 [现有袜体](../handoff_assets/renders/v24_rework/p0-1214/baseline/real-THONG/poses.json)。计数为每组面片对数之和。同一皮肤区域可能贡献多对相交。现有袜体 18 组共 212 个超过 90° 的采样转角，最严重处接近掉头，最细截面直径约 0.034 mm。当前锁边密度高于原包，现有袜体测试进程峰值工作集约 13.5 GiB，未单独测量插件增量。对该模型建议优先试用复制入口。

## 用哪一版复测

| 构建 | 传统包 SHA-256 | 扩展包 SHA-256 |
|---|---|---|
| 原 V2.4.1 | `649e9f6cad2dd7cb016d0174d322135e574f90b3b0fea157e926cb0feb932c7a` | `7f01181ff883050d6afe54c80102c90b6684f4c66c1f02dbc30850bf0be51cd5` |
| [combined2](../handoff_assets/renders/v24_rework/p0-1214/combined2/packages/) | `af50f3890261ae502ea948e3b0cf731d9547c3ce29c443eb13def41adacb997a` | `7c557437788d0ef93f63d997477da32988d9e6f2364c4686c80bfd72f4dfa7ce` |

证据在本机 [p0-1214](../handoff_assets/renders/v24_rework/p0-1214/) 下。V32 工程指纹为 `b7aa508b82fdf315df7124b597115ce15f7a10bf663ede6783cd57db83a2c6a9`。安装与姿态脚本都从 ZIP 加载，日志中记录真实模块路径。两包版本号仍为 2.4.1，锁边节点内部版本升至 2.4.5。回退时停用候选、重装对应原包，打开升级前的副本。

## 几何改动与判据

1. 保留两个入口原有的修改器。使用 `RE_Web_Fit` 的目标作为锁边射线的皮肤表面，在袜体的局部坐标中逐帧采样。回贴间距由前掌宽度的 0.35% 调到 0.31%，已保存的自定义间距保持不变。
2. 沿投影后的夹趾轮廓以约 0.25 mm 的间距重采样，再贴回袜面。沿法向抬升中心前先测对侧皮肤距离。对扫掠后的每个椭圆截面按 10 个方向测量净空，通过截面编号汇总约束并统一缩放。普通露趾沿用原采样密度。
3. 只对半径端点分别收缩的试验 `fit1` 中，顶点间隙已经转正，但复制入口仍有 96 对三角面相交。`fit2` 统一缩放后复制入口还有 4 对，现有袜体也有相交，旧版这一组复跑提前结束。以下只将原包与 `combined2` 进行对比。

[姿态回归](../scripts/check_web_pose.py) 使用 Blender 5.2.2，黑丝 60D、人字夹趾、连指包裹与实体锁边开启，隐藏无关网格。按静止素体三角形中心定位第一趾缝，范围为 `|侧别 × x − 63.5| < 8`、`−75 < y < −52`、`z < 46`（mm），随后跟踪同一批面片。测点到最近皮肤三角形的距离用该面的法向确定正负。连通路径限定在布面实心区（裁切通道 G 小于 −0.05 mm），排除锁边，要求三角形共享整条边。每份 `poses.json` 的 `passed` 只检查连通、截面未塌缩、局部采样间隙与相交。

[独立截面检查](../scripts/inspect_web_pose.py) 把部分可见三角形沿 G = 0 裁开，对保留的面及实体锁边运行双精度分离轴检测。另按真实环间拓扑，在变形后第一趾缝的包围盒内测中心线转角。大于 90° 的记录用于定位回折，不代表独立破洞数量。锁边中心到裁切零线的距离也包含法向抬升。

3 个原动画帧为 1、12、24，原动作中左脚不动。6 个受控姿态为足首 −26°、−12°、0°、+14° 和屈趾 10°、20°。受控帧在副本内停用动作和相应约束后摆动实际变形骨，足部网格由原权重驱动。未测试地面接触、完整舞蹈或其他角色。原工程有 5 个依赖环警告。[素体快照检查](../handoff_assets/renders/v24_rework/p0-1214/route/validation_report.json) 的保护项无变化，源网格有重复位置提示。

## 定位剩余折返

第 24 帧左脚，原包固定帧留样和本轮结果使用相同的素体趾缝包围盒。[四组诊断数据](../handoff_assets/renders/v24_rework/p0-1214/comparison24.json) 中，现有袜体的锁边接触面片对从 280 降至 0，最大转角从 143.3° 增至 158.6°。超过 90° 的环从 7/224 变为 10/588。采样密度不同，计数不能直接当作折角数量增幅。最尖回折仍在同一处，世界坐标约为 (62.03, −70.55, 13.90) mm。复制入口同帧的锁边相交从 43 降至 0，最大转角从 63.5° 降至 52.8°。

| 左脚 60D | 诊断图 | 裁切与锁边 |
|---|---|---|
| 现有袜体，保留 `Subsurf_Smooth`、`Shrinkwrap_NoClip` | [六视角](../handoff_assets/renders/v24_rework/p0-1214/combined2/real-THONG/projections/original_24/overview.png) | [叠图](../handoff_assets/renders/v24_rework/p0-1214/combined2/real-THONG/projections/original_24/07_overlay.png) |
| 从素体复制 | [六视角](../handoff_assets/renders/v24_rework/p0-1214/combined2/evidence/copy-THONG/projections/original_24/overview.png) | [叠图](../handoff_assets/renders/v24_rework/p0-1214/combined2/evidence/copy-THONG/projections/original_24/07_overlay.png) |

六视角依次为脚背、足底、内侧、趾缝、半透明剖面、隐藏皮肤和锁边的线框。图像由求值网格做正交投影，叠图橙色为裁切线附近，蓝色为实体锁边。没有进行 Cycles 或 EEVEE 材质签收。

下一轮从现有袜体的局部回折入手，逐层比较原始边界、平滑后、零线投影后和最终回贴后的相邻环，定位首次反向的位置。修整时同时核对转角、距离和相交，避免以加密或缩小锁边掩盖错误。未覆盖项还包括完整开关矩阵、套环第二趾越界、普通露趾折角和 T5–T7 的完整视觉对照。

## 旧工程与安装

- [V2.4 工程迁移](../handoff_assets/renders/v24_rework/p0-1214/combined2/upgrade/audit.log) 使用真实旧工程副本 `a02ea916835d4611a958566f31bb883cc18bfc966a97dec49e269de8405413e9`，材质 2.8.0 升级到 2.9.0，45 项参数保留。锁边节点另行查版本。前掌临时顶点按静止位置保存相对继承色的差值，避免依赖细分索引顺序。两层各 128 个标记经套环、露趾、关闭、重选夹趾与保存重开后仍匹配。单清水渍不影响破损。仅验证同一几何上的顶点色写入。
- 无趾缝直接切换、同材质预设、跨材质预设、无效颜色四组均拒绝并保持既有状态。跨材质导入在切换前预检趾缝，不承诺任意异常下的事务恢复。
- [3.6.0](../handoff_assets/renders/v24_rework/p0-1214/combined2/install360/audit.log)、[4.2.0](../handoff_assets/renders/v24_rework/p0-1214/combined2/install420/audit.log)、[5.2.2](../handoff_assets/renders/v24_rework/p0-1214/combined2/install522/audit.log) 在隔离目录原生安装和启用，静态双脚两轮四款往返、包边开关、保存重开均通过。[5.2.2 补测](../handoff_assets/renders/v24_rework/p0-1214/combined2/extra/audit.log) 覆盖五组人工位移、左右微调、窄缝、趾长、无缝拒绝、遮罩和 JSON。

## 复跑

在仓库根目录执行。为每次重建更换 `$run`。姿态和旧工程用 5.2.2，安装回归分别改用三个版本，安装时令 `BLENDER_USER_RESOURCES` 指向对应运行目录。复测依赖本地交接目录中的 V32 副本、旧工程、静态网格及 NumPy。只读原始文件，所有写入留在新目录。现有袜体本轮在受控摆骨中间步骤临时隐藏袜体，采样前恢复显示。此做法增加依赖图重建，复跑脚本已改回全程显示。重新构建的 ZIP 时间戳及动态三角化可能有差异，按新一轮哈希和实际测量记录。

```powershell
$base = (Resolve-Path 'handoff_assets/renders/v24_rework').Path
$run = 'verify-' + (Get-Date -Format yyyyMMdd-HHmmss)
$blender = 'D:/3D/Blender/blender-5.2.2-windows-x64/blender.exe'
$env:RE_SILK_PACKAGE_DIR = "$base/$run/packages"
python -B scripts/build_release.py --out-dir $env:RE_SILK_PACKAGE_DIR
$env:BLENDER_USER_RESOURCES = "$base/$run/prefs"
foreach ($entry in 'copy', 'real') {
    & $blender -b --factory-startup --disable-autoexec --offline-mode -t 2 "$base/p0-1214/v32.blend" --python-exit-code 1 -P scripts/check_web_pose.py -- "$run/$entry" $entry THONG
    python -B scripts/inspect_web_pose.py "$base/$run/$entry"
}
& $blender -b --factory-startup --disable-autoexec --offline-mode -t 2 --python-exit-code 1 -P scripts/check_web_upgrade.py -- "$run/upgrade" "$base/p0-1214/old"
& $blender -b --factory-startup --disable-autoexec --offline-mode -t 2 --python-exit-code 1 -P scripts/check_web.py -- "$run/extra" extra
foreach ($ver in '3.6.0', '4.2.0', '5.2.2') {
    $env:BLENDER_USER_RESOURCES = "$base/$run/install-$ver"
    & "D:/3D/Blender/blender-$ver-windows-x64/blender.exe" -b --factory-startup --disable-autoexec -t 2 --python-exit-code 1 -P scripts/check_install.py -- "$run/install-$ver"
}
python -B -m unittest discover -s scripts -p 'test_*.py'
```
