# RE 丝袜插件 V2.4.1 收口与发布任务计划书

> **制定日期**：2026-12-17  
> **目标版本**：`v2.4.1` 正式发布（Blender 4.2–5.x 扩展包 + Blender 3.6–4.1 传统包）  
> **评审基线**：Git `main` 停留在 `a95cab4`（`v2.3.0`）；工作区源码对应候选包 `handoff_assets/renders/v24_rework/dance52/original/StudioReview/`（即 `pkg17`：`39c514b5...` / `f2ab9a34...`）；根目录 `releases/re_silk_addon_v2.4.1_*.zip` 为过期旧包（`7f01181f...` / `649e9f6c...`）。  
> **前序文档**：[V2.4 返工计划](v24-rework-plan.md)、[V2.4.1 交接记录](v241-dot-handoff.md)、[V2.4.1 P0 复测](v241-p0-regression.md)、[MMD 动态贴合回归](mmd52-motion-check.md)

---

## 1. 本轮收口目标与签收红线

V2.4.1 已经完成了核心功能研发（二三趾间可逆人字夹趾、3D 实体锁边、天鹅绒白丝 60D / 哑光肉丝 18D、湿润与破洞手绘遮罩、法式蕾丝/学院罗纹/后中缝/古巴跟、JSON 预设库、13 个 Blender 版本隔离安装通过）。本轮目标不是继续堆新功能，而是**修复独立代码审查与视觉 QA 暴露的实质性缺陷，补齐缺失的 EEVEE Next 验收，对齐真实用户工作流与演示预期，最终产出可公开发布的干净版本**。

### 强制红线（必须全程遵守）

1. **渲染设备规则**：严格遵守 [agent.md](../agent.md) 与 [AGENTS.md](../AGENTS.md)。所有 Cycles 渲染通过 `scripts/cycles_gpu52.py` 先实测 OptiX，仅在试渲失败时切 CUDA，**严禁启用 CPU 或 CPU+GPU 混合渲染**；二者均失败即停并报错。
2. **后台测试规则**：跨版本测试先验证 `blender --version`，首错即停并留日志，禁止连续弹窗。
3. **资产与源数据保护**：`src/cyrene_silk_oneclick/assets/re_preset.blend` **严禁修改**（必须与 Blender 3.6.11 原资产保持字节一致）；不修改用户原始素体网格与原始 VMD 骨骼轨迹。
4. **发布签收底线**：以下 5 项硬门槛**全部通过**方可签收，任意一项未通过不得用其他效果抵扣：
   - P0/P1 已确认代码 Bug 全部修复并补齐自动化单元测试/集成测试；
   - 交叉步大腿轮廓凹陷畸变消除，且插件 UI 对动画序列/单帧校对的能力边界诚实一致；
   - 最终候选包完成 **Blender 5.2 EEVEE Next** 全预设与特效视觉实渲验收；
   - 既有袜体（`NewChar_Stockings`）的 3D 锁边回折历史 P0 项完成复测闭环；
   - `releases/` 双安装包、源码、文档、`.gitignore` 与 Git 提交记录完全同步，跨版本隔离安装全绿。

---

## 2. 任务总表与工期估算

工期按一名熟悉本仓库的 Blender 插件开发者净投入估算（含编码、自测与脚本验收，不含长时间无人值守渲染等待）。

| 编号 | 优先级 | 任务名称 | 核心产出 | 前置 | 估算 |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **T0** | P0 | 基线锁定与仓库治理边界 | 更新 `.gitignore`、隔离历史大文件、清理过期的根目录 `releases/` 草稿包、固定新验收批次目录 | 无 | 0.25 人日 |
| **T1** | P0 | 修复 `mmd_fit.py` 与 `surface_contact.py` 源码缺陷 | 清理残留标记入口、补 `poll()`、支持 `SANDAL` 与多外衣/无鞋饰、修复 `RE_Contact_Field` 尺度硬编码、移除测试辅助函数、兼容非 `D` 骨 MMD 骨架 | T0 | 1–1.5 人日 |
| **T2** | P0 | 修正交叉步大腿畸变与动画工作流闭环 | 约束 `crossing()` 位移幅值与空间分布消除膝上凹陷；收敛普通动画与逐帧校对的体验落差（提供序列校对或明确实时/静帧边界） | T1 | 1–2 人日 |
| **T3** | P0 | 清理 `foot_cutout.py` 定位残留并复测既有袜体锁边回折 | 对齐 `_detect_toe_cleft()` 的 2–3 趾搜索区间、去掉 `"000_Body"` 硬编码；复跑 `NewChar_Stockings` `sections.json` 闭环锁边 >90° 折返问题 | T0 | 1–1.5 人日 |
| **T4** | P0 | 补齐 **EEVEE Next**（Blender 5.2）全矩阵视觉回归 | 最终候选包在 EEVEE Next + Cycles 同机位出图（10 预设 + 露趾/锁边 + 蕾丝/罗纹/后缝 + 湿润/破洞 + 珠光 Glare），零着色器报错与透明穿帮 | T1, T3 | 1–1.5 人日 |
| **T5** | P1 | 材质近景质感与对外展示成片打磨 | 改进重度撕裂描边感、湿斑/汗渍贴肤湿透边线、马油微距针织感、凉鞋边缘平滑度；高采样 + 完整三点光重渲精选展示视频/对比图 | T4 | 1–2 人日 |
| **T6** | P0 | 回归脚本去硬编码与跨版本全量回归 | 消除脚本本机绝对路径硬编码、落盘有效 `validation_report.json`、完成 3.6–5.3.1 隔离安装与 V2.3/V2.4 旧工程迁移复验 | T1–T4 | 0.5–1 人日 |
| **T7** | 发布必验 | 正式打包、文档同步与 Git 发布收口 | 生成最终 `releases/re_silk_addon_v2.4.1_*.zip`（< 500 KB）、更新 `README.md` / `HANDOFF.md` / `releases/readme.txt`、规范 Git 提交与打 Tag | T6（及可选 T5） | 0.5 人日 |

### 两条交付路径

- **路径 A · 最小可发布路径（仅 P0：`T0 → T1 → T2 → T3 → T4 → T6 → T7`）**：约 **5.5–8.5 人日**。确保插件无硬 Bug、跨引擎（EEVEE + Cycles）和跨版本（3.6–5.3.1）均通过真实验收、用户不踩坑、包体与仓库一致；`T5` 中的视觉精细打磨项列为 `V2.4.1` 已知限制并顺延至 `V2.4.2`。
- **路径 B · 完整高品质发布路径（全量 `T0–T7`）**：约 **6.5–10.5 人日**。在功能闭环基础上同步提升重度撕裂/湿斑/马油的近景实物感与对外宣传视频的灯光画质。

---

## 3. 分任务详细实施方案与退回条件

### T0｜基线锁定与仓库治理边界（P0）

**要解决的问题**：当前工作区有 58 个修改/未跟踪项，`releases/` 下的 V2.4.1 ZIP 为 12-13 旧包，`handoff_assets/` 占用 4.38 GB（11,282 文件），且 `.gitignore` 未忽略本地大体积测试资料，极易误提交或误发过期包。

**实施清单**：
- [ ] 更新 [.gitignore](../.gitignore)：明确忽略本地大体积非源码资料（`handoff_assets/`、`测试模型/`、`丝袜实物参考图_PNG/`、`*.docx`、历史过渡包 `releases/re_silk_addon_v2.2_*` / `v2.3.7z` / `v2.4_*` 等），确保 `src/`、核心 `scripts/`、`docs/` 与正式 `releases/` 清晰分层。
- [ ] 清理或归档根目录 `releases/` 中过期的 `re_silk_addon_v2.4.1_*.zip` 与历史草稿包，防止在最终打包前被误分发。
- [ ] 约定本轮全部新验收产物写入 `handoff_assets/renders/v24_rework/rc_final_<日期>/`，保留 `StudioReview/` 与 `p0-1214/` 原貌作历史对照。

**退回条件**：`git status` 仍混入 GB 级渲染/模型未忽略路径，或新验收输出覆盖了旧批次证据。

---

### T1｜修复 `mmd_fit.py` 与 `surface_contact.py` 源码缺陷（P0）

**涉及模块**：
- [mmd_fit.py](../src/cyrene_silk_oneclick/mmd_fit.py)
- [surface_contact.py](../src/cyrene_silk_oneclick/surface_contact.py)
- [__init__.py](../src/cyrene_silk_oneclick/__init__.py)
- [check_pmx52.py](../scripts/check_pmx52.py)

**实施清单**：
- [ ] **修复删袜体后的状态残留死锁**（`mmd_fit.py:178-216`）：
  - 在 `CYRENE_SILK_OT_mmd_fit` 或“素体辅助与清理”面板增加安全清理能力：当选中带有 `re_silk_mmd_owner` 标记的**素体或鞋饰**（或关联袜体已不存在的孤儿对象）时，允许一键清理同 `token` 或当前对象上的 `FIT_NAMES` 修改器、顶点组和 `TAG`，不再被 `POSE_REFIT_MOD` 检查卡死。
- [ ] **修复 `fit_snapshot` 与 `bake_contacts` 缺失 `poll()`**（`mmd_fit.py:237-306`）：
  - 为两个 Operator 补充 `@classmethod def poll(cls, context)`，校验 `context.mode == 'OBJECT'` 及 `context.object` 非空且为 `MESH`，杜绝搜索菜单或脚本调用时抛出 `AttributeError`。
- [ ] **修复 `fit_snapshot` 忽略 `SANDAL` 模式与硬性数量限制**（`mmd_fit.py:292-298`、`surface_contact.py:389-412`）：
  - 根据丝袜着色器节点中的 `OPEN_TOE` 与 `OPEN_TOE_STYLE` 识别 `OFF` / `SANDAL` / `THONG` 三种模式；在 `surface_contact.extract()` 中补齐 `SANDAL` 的 SDF（`RE_Cutout_SDF[:, 0]` + 开口偏移）与锁边提取。
  - 允许 `shoes` 为 `0..N` 件、`clothes` 为 `0..N` 件（无外衣或无鞋饰时跳过对应碰撞阶段，多件时合并参与障碍求解与副本生成），不再硬性报错 `len(shoes) != 1 or len(clothes) != 1`。
  - 处理 `open_toe_piping = False` 时缺少 `RE_Hem_Data` 或全为 0 的安全降级。
- [ ] **修复 `RE_Contact_Field` 身高尺度硬编码与双腿覆盖 Bug**（`surface_contact.py:70-138`）：
  - 将 `add_field()` 几何节点中 `MapRange` 的 `0.18` / `0.40` 乘以 `body` 绑定态高度 `scale`（或在节点上暴露 `Scale` 输入并与 `crossing()` 使用同一标尺），确保矮体型/局部截腿/10× 缩放模型求解与回放一致。
  - 修复 `crossing()` 中 `for sign in (1, -1)` 后者覆盖前者的问题（若双侧均触发，按最大深度合并或保留双中心/选主接触侧并记录告警）。
  - 将 `surface_contact.py:382` 的中段 `import bpy` 移至文件顶部或惰性函数内部，保持纯数值函数可无 Blender 单测。
- [ ] **剥离测试脚本代码并扩展骨骼适配**（`mmd_fit.py:63, 227-235`）：
  - 将仅由 `scripts/check_pmx52.py:308` 调用的 `bind_rigid_heel_copy()`（含硬编码 `'高跟鞋'`）迁出正式插件包，移至 `scripts/check_pmx52.py` 或 `scripts/pmx52_source.py`。
  - 膝盖动态平滑驱动（`mmd_fit.py:63`）增加骨骼名回退映射：依次匹配 `('足D','ひざD','足首D')` → 标准无 `D` 骨 `('足','ひざ','足首')` → 常见英文命名（`thigh/calf/foot` 或 `leg/knee/ankle`），至少保证标准 MMD 与带 `D` 骨 MMD 均生效。
- [ ] **补充自动化测试**：在 `scripts/` 新增单元测试覆盖：删袜体后重新启用动态贴合、`SANDAL` 模式下 `fit_snapshot`、0 鞋/多外衣调用、`scale != 1.0` 下的 `RE_Contact_Field` 一致性、`context.object is None` 时的 `poll()` 安全返回。

**退回条件**：上述任意 1 项未覆盖测试；或 `src/cyrene_silk_oneclick/` 内仍存在仅服务单个测试模型的硬编码函数/顶点组名。

---

### T2｜修正交叉步大腿畸变与动画工作流闭环（P0）

**要解决的问题**：
1. [frames.csv](../handoff_assets/renders/v24_rework/dance52/original/StudioReview/frames.csv) 显示第 17 帧交叉步的 `RE_Contact_Field` 位移达到 `51.6–67.7 mm`，视觉 QA 证实这在守岸人、新版、心·一阶段上造成了肉眼可见的**膝上大幅内凹 + 大腿中段鼓包 + 胯部黑缝**。
2. 演示视频中 **40.0%（908/2,270 帧）** 袜层与 **41.6%（944/2,270 帧）** 外衣依赖 `FrameFit` 逐帧 Python 后处理才达成 0 穿模，而普通用户在 Blender 时间轴播放/动画渲染时无法使用该求解器。

**实施清单**：
- [ ] **重构交叉步接触响应分布**（`surface_contact.py:37-84`）：
  - 诊断第 17 帧 67.7 mm 畸变根因：检查当前支撑腿→抬起膝方向（`direction`）、`0.18..0.40` 局促衰减核是否导致膝上局部骤缩。
  - 改为**更宽缓的解剖平滑衰减核 + 安全位移上限 + 两侧分担比例**（例如避免在膝上短距离内把单侧皮肤硬推进去 5–6 cm），并同时校验大腿根部不拉裂黑缝。
  - 对 `守岸人`、`新版·合并`、`心·一阶段` 的第 17 帧输出修改前后同机位对比图，人工/视觉 QA 确认轮廓自然且无穿插。
- [ ] **明确并补齐真实用户的动画校对方案**（二选一，建议实现方案 1）：
  - **方案 1（推荐，闭环用户体验）**：
    - 先排查 908 帧袜层 `surface_pass` 触发点，把其中可前移到静态/实时层的部分（如闭趾趾甲间隙、固定偏移裕量）优先合并进 `shell_fit.py` / `mmd_fit.py` 实时修改器，显著降低普通播放穿模率；
    - 为 `FrameFit` 增加可选的 **“序列校对烘焙（导出帧缓存 / 逐帧静帧渲染辅助）”** 或明确的 UI 提示，让需要 0 穿模成片的用户可以直接通过插件按钮复现与演示视频一致的结果，无需手写 Python 脚本。
  - **方案 2（若不增序列烘焙）**：
    - 优先通过实时修改器压低常规动画穿模率，并在 UI 按钮说明、面板提示、`README.md` 与演示说明中**显式标注**普通时间轴实时播放的实测穿模统计，杜绝“演示效果与实际体验不符”。

**退回条件**：第 17 帧仍出现肉眼可见的大腿膝上凹陷/葫芦状畸变；或演示视频采用的能力在插件 UI 中无法复现且未如实披露普通播放实测结果。

---

### T3｜清理 `foot_cutout.py` 定位残留并复测既有袜体锁边回折（P0）

**要解决的问题**：
1. [v241-p0-regression.md](../docs/v241-p0-regression.md#L7-L14) 记录了 `NewChar_Stockings` 现有袜体入口在 18/18 姿态下均出现锁边回折（>90° 采样转角，最大 179.9°），该 P0 失败项至今未见复测闭环记录。
2. [foot_cutout.py](../src/cyrene_silk_oneclick/foot_cutout.py#L84) 硬编码 `"000_Body"`；`_detect_toe_cleft()`（[L141-L180](file:///d:/Code/re-silk-addon/src/cyrene_silk_oneclick/foot_cutout.py#L141-L180)）注释改为 2–3 趾，但搜索带 `0.29..0.43` 与默认 `0.345` 仍是旧 1–2 趾区间。

**实施清单**：
- [ ] 校准 `foot_cutout.py` 中 `_detect_toe_cleft()` 的搜索区间、回退比例和注释，与 `toe_web.py` 的 2–3 趾定义完全一致；移除 `cand.name == "000_Body"` 的测试场景名硬编码（改用 `re_silk_source_body` 属性、同骨架顶点数与包围盒匹配）。
- [ ] 使用当前最新构建包在 Blender 5.2.2 上重新执行 [check_web_pose.py](../scripts/check_web_pose.py) 与 [inspect_web_pose.py](../scripts/inspect_web_pose.py)，分别覆盖 `copy`（从素体复制）和 `real`（现有袜体 `NewChar_Stockings`）两条入口：
  - 注意检查 `check_web_pose.py` 与 `inspect_web_pose.py` 中的趾缝定位框坐标是否已同步到 **第二/三趾间（`x ≈ ±73 mm`）**，避免沿用旧 1–2 趾坐标（`x ≈ ±63.5 mm`）造成假阳性/假阴性。
  - 若 `real` 入口仍出现 >90° 锁边回折，按 [v241-p0-regression.md](../docs/v241-p0-regression.md#L48) 逐层定位首次反向节点（原始边界 → 平滑 → 零线投影 → 重采样回贴）并彻底修复，**禁止用缩小锁边或盲目加密采样掩盖折返**。
- [ ] 保存双入口 `poses.json`、`sections.json` 与第 24 帧六视角 + 锁边叠图至新验收目录。

**退回条件**：`copy` 或 `real` 任意入口在 `sections.json` 中仍有布面/锁边穿肤，或 `real` 入口未解释/未解决的 >90° 严重掉头回折；或定位脚本仍在检验已废弃的 1–2 趾坐标。

---

### T4｜补齐 **EEVEE Next（Blender 5.2）** 全矩阵视觉回归（P0）

**要解决的问题**：整个 V2.4.1 返工共 10,963 张图中，最终版 **0 张 EEVEE Next 实渲图**。插件对外主打“EEVEE / Cycles 双引擎一键同步”，缺少 EEVEE Next 验收属于重大发布盲区。

**实施清单**：
- [ ] 新增可复用回归脚本 `scripts/render_eevee52.py`（或扩展 [render_materials52.py](../scripts/render_materials52.py) 支持 `--engine EEVEE`），强制从候选 ZIP 隔离加载（禁止直接导入工作区 `src/`）。
- [ ] 在 Blender 5.2.2 **EEVEE Next** 下使用 `test_scene` 完整三点布光（保留轮廓分离）渲染以下必验项，并与同机位 Cycles 对照：
  1. **全部 9 款材质预设**（黑丝 60D、白丝 15D、天鹅绒白丝 60D、哑光肉丝 18D、渔网袜、珠光黑、珠光肉、马油黑、马油肉），验证无粉红缺失纹理、无节点编译失败、无异常黑块或透明排序炸裂；
  2. **露趾与 3D 锁边**：闭趾 / 凉鞋露趾 / 人字夹趾（实体锁边开、关两组），确认 EEVEE 顶点属性槽位未超限（验证 `RE_Cutout_SDF` + `RE_Hem_Data` 打包生效）；
  3. **花纹与特效**：经典罗纹 / 法式蕾丝 / 学院条纹、后中缝 + 古巴跟、涉水 / 雨淋、轻微勾丝 / 经典抽丝 / 重度撕裂；
  4. **珠光星光辉光**：验证 `cyrene_silk.setup_glare` 在 Blender 5.2 合成器下开启/关闭生效且 EEVEE 渲染出真实辉光。
- [ ] 输出带完整参数与引擎标注的 EEVEE vs Cycles 拼图与 `images.jsonl`（确认 `engine == "BLENDER_EEVEE"` 或 `"BLENDER_EEVEE_NEXT"`）。

**退回条件**：EEVEE Next 出现着色器编译报错、属性槽位溢出导致裁切/遮罩失效、袜口外透明区出现幽灵高光、渔网后缝断线或无真实 EEVEE 渲染日志。

---

### T5｜材质近景质感与对外展示成片打磨（P1，高质量发布路径）

**要解决的问题**：视觉 QA 在 `material52_1214` 材质矩阵与 `StudioReview` 舞蹈片中发现了明确的观感短板。

**实施清单**：
- [ ] **重度撕裂（`materials.py` `_apply_tears`）**：削弱破口四周过硬、等宽的“粗黑描边”卷边，增加断丝毛躁边缘与局部渐变拉扯感，避免远景像白点贴纸。
- [ ] **湿斑与汗渍（`materials.py` `_apply_wet_surface`）**：强化湿润区贴肤透肉与微弱水膜反光、收敛模糊脏斑感，增加自然的毛细干湿边线过渡。
- [ ] **马油系列微距**：在保持强纵向油光带的同时，叠加微弱细密针织底纹，减轻近景纯漆皮/乳胶管观感。
- [ ] **凉鞋露趾边缘光顺**：排查 `SANDAL` 在脚背与脚踝转折处的局部多边形折角（对应 `feet_check.png` 问题），提升弧线顺滑度。
- [ ] **对外展示图与精选视频重渲**：
  - README 展示图更新为 V2.4.1（覆盖新增预设、法式蕾丝、露趾夹趾、湿润/破洞等，Cycles + EEVEE Next 双引擎）。
  - 若对外发布舞蹈对比视频，从 5 模型中挑选代表模型与关键段落，将采样提升至 `≥ 16–32 spp`、`max_bounces ≥ 4`、补回辅助轮廓光与柔和背景分离，避免 `4 spp` 涂抹丢失针织纹理与暗部融进黑底。

**退回条件**：调整材质后导致 `BUILDER_VERSION` 未递增（旧工程无法迁移）、或原有优秀预设（法式蕾丝/学院罗纹/渔网/珠光）出现画质回退；或修改后未走 OptiX → CUDA 规则重渲对照。

---

### T6｜回归脚本去硬编码与跨版本全量回归（P0）

**涉及脚本**：[review_original52.py](../scripts/review_original52.py)、[check_pmx52.py](../scripts/check_pmx52.py)、[check_dance_versions.ps1](../scripts/check_dance_versions.ps1)、[check_install.py](../scripts/check_install.py)、[check_web_upgrade.py](../scripts/check_web_upgrade.py)

**实施清单**：
- [ ] **消除脚本绝对路径硬编码**：
  - `review_original52.py:114` 的 `D:/工程文件/Blender/10-6` 改为环境变量/CLI 参数（如 `RE_VMD_DIR`），缺失时明确提示路径配置；
  - `check_pmx52.py:132` 的 MMD Tools 扩展路径改由 `bpy.utils.user_resource('EXTENSIONS')` 或环境变量定位。
- [ ] **清理或落盘 `validation_report.json`**：确保最终验收目录中的 `validation_report.json` 记录真实的已执行检查项、通过状态与数值指标，不再交付 `checks: [] / overall_status: "WARN"` 的空壳文件。
- [ ] **执行全套回归验证（必须基于最新打包的候选用 ZIP）**：
  1. 全部纯 Python 单元测试（`unittest discover` + `test_fishnet_uv.py`）；
  2. **13 个 Blender 版本**（`3.6.0` 至 `5.3.1`）使用 `check_dance_versions.ps1` 先跑 `-StartupOnly`，再跑隔离安装 + 保存重开 + 动作抽查；
  3. **Blender 5.2.2 旧工程迁移回归**（`check_web_upgrade.py`）：验证 V2.3 / V2.4 旧 `.blend` 打开自动升级、参数保留、遮罩跨款式保留、失败回滚与重新打开稳定；
  4. **Blender 3.6.0 与 4.2.0 关键视角补测**：验证 3.6 传统包与 4.2 扩展包在静态与简单变形下的切换和保存重开。

**退回条件**：任一目标版本安装/保存重开失败、日志中实际加载模块路径指向工作区 `src/` 而非隔离安装目录、或 `BUILDER_VERSION` / `PIPING_GN_VERSION` 迁移校验失败。

---

### T7｜正式打包、文档同步与 Git 发布收口（P0 / 发布必验）

**实施清单**：
- [ ] 运行 `python -B scripts/build_release.py` 重新构建最终双包输出至 `releases/`：
  - `releases/re_silk_addon_v2.4.1_blender4.2_5.x.zip`（< 500 KB，CRC 校验通过）
  - `releases/re_silk_addon_v2.4.1_blender3.6_4.1.zip`（< 500 KB，CRC 校验通过，含自动注入 `bl_info`）
  - 核对两包内所有源码与当前 `src/cyrene_silk_oneclick/` 字节级一致，且 `re_preset.blend` SHA-256 与 V2.3.0 原文件完全一致。
- [ ] 同步更新项目文档：
  - [README.md](../README.md)：升级至 **V2.4.1**，补充 10 款预设、露趾（凉鞋/人字夹趾二三趾间 + 3D 锁边）、湿润/破洞手绘遮罩、法式蕾丝/学院罗纹/后中缝/古巴跟、预设库、MMD 动态贴合说明及新版展示图；
  - [HANDOFF.md](../HANDOFF.md)：更新至 V2.4.1 最终基线、版本 Schema 表（`BUILDER_VERSION`、`PIPING_GN_VERSION`、`TOE_COORD_VERSION`）、最终 ZIP SHA-256 与已知限制；
  - `releases/readme.txt`：从旧版 `v2.0` 同步至 `v2.4.1` 安装与使用说明。
- [ ] **同步更新本机 Blender 5.2 已安装扩展**（如需实机验证），确认 UI 面板标题、按钮、预设库和快捷键正常。
- [ ] **Git 规范提交**：
  - 审核 `git status` 与 `git diff --stat`，按主题拆分为清晰 Commit（核心插件源码与资产、回归测试与脚本、文档与最终发布包），确保工作区干净；
  - 待用户最终确认后，再打 `v2.4.1` Tag 并推送 GitHub / 发布 Release（**未获用户明确确认前不执行 `git push` 或发布 Release**）。

---

## 4. 标准复测命令清单（Windows PowerShell 5.1）

> 在项目根目录 `D:\Code\re-silk-addon` 执行。以下脚本兼容 Windows PowerShell 5.1（不使用 `&&`）。

```powershell
# 0. 初始化本轮独立验收目录与候选包
$run = 'rc_final_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
$base = (Resolve-Path 'handoff_assets/renders/v24_rework').Path
$pkgDir = Join-Path $base "$run/packages"
$blender52 = 'D:\3D\Blender\blender-5.2.2-windows-x64\blender.exe'

python -B scripts/build_release.py --out-dir $pkgDir
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
$env:RE_SILK_PACKAGE_DIR = $pkgDir

# 1. 纯 Python 单元测试（含 OptiX/CUDA 契约、渔网共形 UV、MMD/截面单测）
python -B -m unittest discover -s scripts -p 'test*.py' -v
if ($LASTEXITCODE -ne 0) { throw 'Unit tests failed' }
python -B scripts/test_fishnet_uv.py
if ($LASTEXITCODE -ne 0) { throw 'Fishnet UV test failed' }

# 2. 既有袜体 + 复制入口双线姿态与锁边回折复测（T3）
$env:BLENDER_USER_RESOURCES = Join-Path $base "$run/prefs52"
foreach ($entry in 'copy', 'real') {
    & $blender52 -b --factory-startup --disable-autoexec --offline-mode -t 2 `
        "$base/p0-1214/v32.blend" --python-exit-code 1 `
        -P scripts/check_web_pose.py -- "$run/$entry" $entry THONG
    if ($LASTEXITCODE -ne 0) { throw "check_web_pose failed: $entry" }
    python -B scripts/inspect_web_pose.py "$base/$run/$entry"
    if ($LASTEXITCODE -ne 0) { throw "inspect_web_pose failed: $entry" }
}

# 3. 旧工程升级与异常输入补测（T6）
& $blender52 -b --factory-startup --disable-autoexec --offline-mode -t 2 `
    --python-exit-code 1 -P scripts/check_web_upgrade.py -- "$run/upgrade" "$base/p0-1214/old"
if ($LASTEXITCODE -ne 0) { throw 'Upgrade test failed' }

& $blender52 -b --factory-startup --disable-autoexec --offline-mode -t 2 `
    --python-exit-code 1 -P scripts/check_web.py -- "$run/extra" extra
if ($LASTEXITCODE -ne 0) { throw 'Extra checks failed' }

# 4. 13 个 Blender 版本启动 + 隔离安装 + 动作抽查（T6）
$versions = '3.6.0','4.0.0','4.0.1','4.0.2','4.1.1','4.2.0','4.3.2','4.4.3','4.5.17','5.0.1','5.1.2','5.2.2','5.3.1'
.\scripts\check_dance_versions.ps1 -StartupOnly -Versions $versions
if ($LASTEXITCODE -ne 0) { throw 'Startup check failed' }

# 将候选包复制到 dance52/original/<pkgName> 后运行隔离回归
$pkgName = 'pkg_' + (Get-Date -Format 'yyyyMMddHHmmss')
$dancePkg = Join-Path $base "dance52/original/$pkgName"
New-Item -ItemType Directory -Path $dancePkg -Force | Out-Null
Copy-Item "$pkgDir\*.zip" $dancePkg
.\scripts\check_dance_versions.ps1 -Versions $versions -Package $pkgName -Batch "RC_$pkgName-"
if ($LASTEXITCODE -ne 0) { throw 'Cross-version compat failed' }
```

---

## 5. 发布前签收核对表与回退方案

### 最终签收核对表

- [ ] `src/cyrene_silk_oneclick/` 内无硬编码测试场景名、模型顶点组名或测试专用函数；
- [ ] 所有新增与已有纯 Python 测试全部通过（退出码 `0`）；
- [ ] `mmd_fit.py` 删袜体清理、`SANDAL` 校对、多外衣/0 鞋饰、`poll()` 保护、`RE_Contact_Field` 尺度一致均已实测通过；
- [ ] 第 17 帧交叉步三模型实渲无膝上凹陷畸变与胯部异常黑缝；
- [ ] `NewChar_Stockings` 与复制入口的 `poses.json` / `sections.json` 闭环通过；
- [ ] Blender 5.2 **EEVEE Next** 全预设、露趾锁边、花纹特效、珠光 Glare 视觉验收图全部落盘并人工目检通过；
- [ ] 所有 Cycles 验收日志均记录 `GPU probe OPTIX`、实际 GPU 后端及 `'CPU', False`，无 CPU 渲染；
- [ ] 13 个 Blender 版本（3.6.0–5.3.1）隔离安装、保存重开、动作抽查全部通过，实际加载路径均在隔离目录内；
- [ ] 根目录 `releases/re_silk_addon_v2.4.1_*.zip` 已刷新且 SHA-256 与验收日志、文档记录完全一致；
- [ ] `README.md`、`HANDOFF.md`、`releases/readme.txt` 与 Git 提交记录同步完成，`re_preset.blend` 字节未变动。

### 回退方案

- **用户侧回退**：停用并卸载 `V2.4.1`，按 Blender 版本重新安装已正式发布的 `v2.3.0` 安装包（GitHub Release `v2.3.0` 或仓库 `releases/re_silk_addon_v2.3_*.zip`），并打开升级前保存的 `.blend` 副本（不要用新版保存覆盖原工程）。
- **代码侧回退**：所有未发布修改均保留在本地提交/分支历史中，必要时可直接 `git checkout a95cab4` 恢复至 `v2.3.0` 干净基线。
