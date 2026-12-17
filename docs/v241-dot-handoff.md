# V2.4.1 夹趾袜返工交接与验收记录

2026-12-13　**退回补验，禁止按成品签收。** 拟由用户指定的 Codex Dot 执行，当前会话独立验收。此文件只记录待办，尚未收到 Dot 的接单回执。

## 交付基线

执行范围见 [V2.4 任务计划书](v24-rework-plan.md)。代码在 src/cyrene_silk_oneclick，证据根目录为 [v24_rework](../handoff_assets/renders/v24_rework/)。保留原始工程、原包、旧对照和已有工作区改动。每次重建另存一轮，记录完整哈希。

| 候选包 | SHA-256 |
|---|---|
| [传统包](../releases/re_silk_addon_v2.4.1_blender3.6_4.1.zip) | `649e9f6cad2dd7cb016d0174d322135e574f90b3b0fea157e926cb0feb932c7a` |
| [扩展包](../releases/re_silk_addon_v2.4.1_blender4.2_5.x.zip) | `7f01181ff883050d6afe54c80102c90b6684f4c66c1f02dbc30850bf0be51cd5` |

本轮增加按第一趾缝定位的临时前掌网格，切回普通袜恢复原网格。增加左右微调、贴合修正、套环范围限制及实体锁边校正。材质构建版本 2.9.0，裁切属性版本 5，锁边节点版本 2.4.4。当前候选包只供验证。

## 可采信的验收结果

| 验收项 | 记录与边界 |
|---|---|
| 原生安装、启用、保存重开 | [3.6.0](../handoff_assets/renders/v24_rework/install360.log)、[4.2.0](../handoff_assets/renders/v24_rework/install420.log)、[5.2.2](../handoff_assets/renders/v24_rework/install522.log) 均在隔离目录安装。使用 V32 静态下肢，双脚两轮四款切换，包边开关各一轮。测试脚本已修正重复注销插件的问题。 |
| 趾间连接 | [检测程序](../scripts/check_web.py) 使用求值后的三角形、着色器裁切通道和锁边标记，要求前掌局部有共边连通路径。断带、横移和仅剩锁边均须被拒绝。该检测不能证明没有穿模。 |
| 异常输入与姿态 | [4.2.0 补测](../handoff_assets/renders/v24_rework/c420extra.log) 通过五组人工变形、窄缝、趾长变化、无缝拒绝、左脚微调、遮罩和 JSON 回读。JSON 用旧版号模拟。 |
| 从素体复制 | [5.2.2 原工程复制入口](../handoff_assets/renders/v24_rework/prodcopy.log) 通过切换、保存重开及左脚连通检测。隐藏了无关网格。 |
| 最新局部图 | [拇趾套环](../handoff_assets/renders/v24_rework/final52/loop.png)、[普通露趾](../handoff_assets/renders/v24_rework/final52/sandal.png)、[针织](../handoff_assets/renders/v24_rework/final52/knit_macro.png)、[参数](../handoff_assets/renders/v24_rework/final52/images.jsonl)。普通露趾上缘仍有局部折角，套环近景可见清晰织纹。 |

## 退回 Dot 执行的项目

1. **P0，重做最终构建的穿趾证据。** [原场景现有袜体记录](../handoff_assets/renders/v24_rework/b522real.log) 和 [第一轮材质结果](../handoff_assets/renders/v24_rework/look1.log) 来自 ca9ac421 开头的中间包。不能用它们给 7f01181f 开头的扩展包签字。用最终 ZIP 重跑原场景两个入口，保留第 24 帧左脚 60D、相同曝光与相机、连趾开关和包边开关组合。交完整白模六视角、透明剖面、裁切与锁边叠图、带坐标的三组失败样本。早期 [隐藏素体](../handoff_assets/renders/v24_rework/white3/05_isolated.png) 和 [线框](../handoff_assets/renders/v24_rework/white3/06_wire.png) 仅供定位。
2. **P0，核对实际变形与升级。** 两只脚分别给平放、踮脚、屈趾和过渡帧。按各自姿态追踪趾缝，记录穿透点、脱离距离和锁边误差。打开旧工程副本，核对材质、绘制遮罩、预设、切回连趾和再打开。预设或贴合失败时须保留前一款式。验证临时前掌上的绘制能否跨款式保留。
3. **P1，款式和材质。** 调平普通露趾的局部折角，复核套环对第二趾零覆盖。按任务书 T4–T6 同灯光、同距离补齐所有对照。重新取景，让袜口整圈、破损主体与勾丝落在画面内，修正涉水后接近裸肤的问题。现有 [破损图](../handoff_assets/renders/v24_rework/look1/rip.png) 主体切出下边，不能验收。
4. **发布回归。** 在每个目标版本用隔离安装器，按 [安装测试](../scripts/check_install.py) 和 [渲染脚本](../scripts/render_web.py) 留下实际模块路径、ZIP 哈希、完整日志、原始图、参数和失败清单。3.6 与 4.2 补关键角度，5.2 补 Cycles 和 EEVEE。每次修改后重新核对两个包。回复改动文件、证据目录及未通过项，由验收方直接复跑。

**回退**　保留旧工程副本。停用候选版本，按 Blender 版本重新安装 [V2.4 传统包](../releases/re_silk_addon_v2.4_blender3.6_4.1.zip) 或 [V2.4 扩展包](../releases/re_silk_addon_v2.4_blender4.2_5.x.zip)，打开升级前副本。不要用经新版保存的文件覆盖原工程。
