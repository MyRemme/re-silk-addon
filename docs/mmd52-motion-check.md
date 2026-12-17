# MMD 动态贴合回归

## 跨版本测试环境

在项目根目录打开 PowerShell。脚本按 `D:\3D\Blender\blender-<版本>-windows-x64\blender.exe` 查找 Blender。可用 `-BlenderRoot` 指定另一处安装根目录。运行时无需 Blender 安装 ZIP。缺少指定版本或启动失败时立即停止，不继续启动后续版本。

```powershell
$versions = '3.6.0','4.0.0','4.0.1','4.0.2','4.1.1','4.2.0','4.3.2','4.4.3','4.5.17','5.0.1','5.1.2','5.2.2','5.3.1'
.\scripts\check_dance_versions.ps1 -StartupOnly -Versions $versions
.\scripts\check_dance_versions.ps1 -Versions '4.0.2' -Package pkg17
```

第一条脚本命令只检查版本启动。第二条在隔离目录安装插件、保存重开并检查动作。默认插件包为 `dance52/original/pkg17`，与 StudioReview 的候选包一致。要验证新构建，请将两份插件 ZIP 放到 `dance52/original` 下的新目录，并通过 `-Package` 指定目录名。每轮自动生成新批次名，也可用 `-Batch` 指定未用过的前缀。

以上 `dance52` 位于 `handoff_assets/renders/v24_rework/` 下。启动和安装日志保存在批次目录，动作结果位于 `original/<批次名>`。两组历史 4.0.2 变体的 DLL 和还原说明保存在 `D:\3D\Blender\RE-Silk-4.0.2-variants`。

## 验收资料

- [三点布光验收](../handoff_assets/renders/v24_rework/dance52/original/StudioReview/index.html) 保留视频、逐帧报告、插件包和校验清单。`original/pmxLight0` 至 `pmxLight4` 保留完整 PNG 序列。
- [早期动作校对](../handoff_assets/renders/v24_rework/dance52/Review/index.html) 和 `original/Review` 保留成片。旧批次只保留关键帧、问题对照与记录，完整重做这些旧视频需要补渲缺失帧。请另建批次，避免覆盖验收记录。

## 插件操作

在物体模式选择绑定骨架的独立腿部网格，使用“复制外层并套丝袜”，保持姿态回贴开启。先选需要留出间距的独立鞋饰，最后加选闭趾袜体并保持其为活动物体。点击“MMD 动态贴合（先选鞋饰）”。可在启用之后切换人字夹趾或凉鞋露趾。再次点击可以移除本次添加的修改器与顶点组。

此功能会同时改变腿部、袜体和选中鞋饰的求值结果。膝部使用局部平滑，鞋饰使用腿部表面采样和法线位移。较长的鞋底边会增加简单细分。未选择鞋饰时只修正膝部。独立趾甲按材质名中的 nail 排除。准备时应分离上衣、裙摆、头发和鞋饰，保留 PMX 顶点权重，使用直立的静止姿态和一致的对象缩放。源文件无需覆盖。

## 回归步骤

脚本针对本仓库“测试模型”内的 5 份 PMX。依赖 Blender 5.2.2，以及安装在用户 5.2 扩展目录的 MMD Tools。对各模型单独启动后台 Blender，使用工厂设置、离线模式、关闭自动执行和两个工作线程。以模型编号 0 为例，其他编号依次为 1 至 4。输出在 `handoff_assets/renders/v24_rework/mmd52` 下。

1. 用 `scripts/build_release.py --out-dir handoff_assets/renders/v24_rework/mmd52/candidate` 构建当前插件。
2. 使用 `-P scripts/mmd_bake52.py -- 0` 进行 PMX 刚体、关节与 IK 求解。此步重建相应编号的 rig 文件。
3. 使用 `-P scripts/check_pmx52.py -- check0 0 mmd candidate fit` 重放求解结果并检查几何。在同一目录使用新的批次名称，以免混合不同测试记录。
4. 使用 `-P scripts/check_pmx52.py -- original0 0 mmd_skin candidate` 对比开启与关闭膝部修正的素体自相交。
5. 使用 `-P scripts/check_pmx52.py -- views0 0 mmd_render candidate fit` 拍摄动作关键帧。GPU 内核依次探测 OptiX 和 CUDA，均不可用则停止。刚体求解、网格求值和碰撞检测仍使用处理器。
6. 从项目根目录使用 `python -B scripts/mmd52_checks.py handoff_assets/renders/v24_rework/mmd52/rig0.json handoff_assets/renders/v24_rework/mmd52/check0/poses.json` 独立复核结果。单元测试用 `python -B -m unittest discover -s scripts -p 'test*.py'`。

## 解释结果

- MMD Tools 导入骨架与物理，按 30 帧每秒逐帧运行 64 帧程序化动作。每帧保存骨骼相对静止姿态的矩阵。复用求解结果时，用原始变形权重驱动独立腿部和鞋饰，使用线性蒙皮。
- `hits` 按袜面与锁边分别记录对左右腿皮肤的相交对数。`contact` 是完整鞋饰和独立趾甲对袜面与锁边的相交统计。`shoe_skin` 为独立部件对皮肤的接触，心的原有趾甲接合与鞋饰接触分开处理。
- 人字夹趾在第二与第三趾之间。绯雪的前掌缺失趾形，只能检验估算带和原网格的连接。每帧检查前掌裁切标记、边长变化，以及估算带两端与原网格的共边和高度跨度。
- 这套测试不包含用户自定义 VMD、原生 MikuMikuDance 播放器、地面、裙摆、头发或连续碰撞检测，不能代替具体镜头的检查。
