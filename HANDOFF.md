# 交接文档 — RE 丝袜预设 Blender 插件（re-silk-addon）

> **交接时间**：2026-12-17（GMT+8）  
> **仓库地址**：https://github.com/MyRemme/re-silk-addon  
> **版本状态**：**V2.4.1 正式发版候选已完成全部源码修复、视觉验收、13 版本跨版回归、官方双包构建与本地 Git 提交（未推送远端 / 未发布 GitHub Release，待用户确认后推送）**

---

## 0. 一句话现状

**V2.4.1 已完成 T0–T7 全链路闭环**：修复了 `mmd_fit.py` / `surface_contact.py` / `foot_cutout.py` / `toe_web.py` / `__init__.py` 全部确认的 P0/P1 缺陷（含保体积膝部平滑彻底消除第 17/18 帧大腿葫芦状凹陷与膝下小腿台阶、尺度自适应跨步接触场、新增「逐帧校对渲染序列」算子、第二–第三趾缝对齐与对壁射线限幅、高密网格细分防 OOM 保护）；完成 Blender 5.2.2 **EEVEE Next 全部 9 款预设 + 12 项功能 + 6 组 EEVEE/Cycles GPU 同机位对照（33 张成图）** 视觉验收并生成 3 张 `docs/showcase_v241_*.jpg` 更新至 `README.md`；在**最终冻结安装包**上全绿通过 **27 项纯 Python 单元测试**、**Blender 5.2.2 专项集成/开孔/V2.4 升级迁移测试** 以及 **全部 13 个 Blender 版本（`3.6.0` – `5.3.1`）隔离安装、保存重开与动态贴合兼容回归**。

---

## 1. 版本与内部 Schema 约定

| 标识 | 当前值 | 说明 |
| --- | --- | --- |
| 对外版本号 | `2.4.1` (`v2.4.1`) | 用于 `blender_manifest.toml`、`scripts/build_release.py`（含 3.6 `bl_info`）、面板标题、`releases/re_silk_addon_v2.4.1_*.zip`、`README.md` |
| `materials.BUILDER_VERSION` | `"2.9.3"` | 材质节点组 `re_silk_builder_ver`；`_V23_MIGRATION_DEFAULTS` 已包含 `"2.9.2"` 以自动迁移早期工程 |
| `foot_cutout.PIPING_GN_VERSION` | `"2.4.9"` | 3D 实体锁边几何节点（含对壁射线限幅 + 3 轮位置平滑防折角） |
| `foot_cutout.TOE_COORD_VERSION` | `7` | 第二–第三趾缝对齐 + 平滑凉鞋脚踝过渡（6 轮拉普拉斯光顺） |
| `re_silk_gn_ver` | `"2.4.0"` | 主曲率物理应变驱动 GN 补丁版本 |
| `re_silk_fishnet_uv_version` | `1` | 周期谐波共形渔网 UV（`RE_Fishnet_UV`） |

---

## 2. 最终发布包与受保护资产校验

| 文件 | 大小 | SHA-256 | 状态 |
| --- | --- | --- | --- |
| `releases/re_silk_addon_v2.4.1_blender4.2_5.x.zip` | 449,923 B (439.4 KB, 16 文件) | `6b000357287d29b05d7411186c8a76cf7e5834fb24d7ed28b01eb923b8432c34` | CRC OK, < 500 KB, 与实测 `pkg20final` 逐字节一致 |
| `releases/re_silk_addon_v2.4.1_blender3.6_4.1.zip` | 450,191 B (439.6 KB, 15 文件) | `55466d8497cfc83d06dc73c2a83fc4fad21e163671767d7f20cea82493477c95` | CRC OK, < 500 KB, 与实测 `pkg20final` 逐字节一致 |
| `src/cyrene_silk_oneclick/assets/re_preset.blend` | 与 `HEAD` (v2.3.0) 一致 | `f05f6291aae331139a8912510ffdd353331b2085977994dbb409574b8f790b4b` | **未改动，保持 Blender 3.6.11 原生兼容** |

---

## 3. V2.4.1 核心改动摘要

1. **T1 — MMD 动态贴合与跨步接触修复（`mmd_fit.py`, `surface_contact.py`, `__init__.py`）**：
   - 多骨架腿部链识别（`find_knee_chain`）：支持日语 D 骨（`左/右足D`）、标准 MMD 骨（`左/右足`）、Rigify（`thigh.L/R`, `DEF-*`）、UE/FBX、VRM、Mixamo。
   - `RE_Contact_Field` 尺度自适应（按素体高度缩放 `Falloff` `From Min/Max`），`crossing()` 修复双侧同时触发时 `best_offset` 覆盖问题。
   - `FrameFit`、`extract()` 与 `CYRENE_SILK_OT_fit_snapshot` 支持 `OFF`/`SANDAL`/`THONG` 及 `0..N` 件鞋饰与外衣；全部操作员补齐 `poll` 防护。
   - 新增「逐帧校对渲染序列」（`cyrene_silk.render_fit_sequence`）与孤立残留标记清理入口（`has_fit_data` / `remove(..., force=True)`）。
   - 清理生产源码中的测试硬编码（`bind_rigid_heel_copy` 移至 `scripts/check_pmx52.py`）。
2. **T2 — 第 17/18 帧大腿葫芦状形变与小腿台阶彻底消除（`mmd_fit.py`, `surface_contact.py`）**：
   - 定位真正根因：原 20 + 最高 179 轮非保体积 `SMOOTH` 在深屈膝时把 `h ∈ [0.364, 0.776]` 腿筒压塌近 29%。
   - 改为前置保体积 `CORRECTIVE_SMOOTH`（`LENGTH_WEIGHTED` + `ORCO`，14 轮）+ 仅限膝后折痕的 C¹ 平滑钟形权重（raised-cosine × smoothstep）`RE_MMD_Knee左/右`，同时保持鞋饰/脚踝零穿模与宽衰减带（`0.12..0.72`、`CONTACT_MARGIN_RATIO = 0.0115`）。
   - 在模型 0、1、3 第 17/18 帧双材质（天鹅绒白丝 / 哑光肉丝）对比视觉验收中全部 **PASS**。
3. **T3 — 足部开孔、趾蹼与防爆保护（`foot_cutout.py`, `toe_web.py`）**：
   - 清除 `"000_Body"` 硬编码；`_detect_toe_cleft()` 对齐第二–第三趾缝（`0.41..0.64`），`toe_web.py` 收紧上界至 `0.61` 防止闭合通道误跳至三四趾缝。
   - `lift_contact()` 加入对壁射线限幅（`0.44 * wall_w` / `0.28 * wall_w`）+ 3 轮位置平滑；`sdf_sandal` 脚踝处改为平滑过渡。
   - `toe_web.py` 增加高密前掌网格（`>= 35,000` 顶点）下的可逆 `SUBSURF` 防 OOM 保护（临时限至 1 级，退出夹趾自动还原）。
4. **T4/T5 — EEVEE Next 全矩阵回归、材质精修与 README 展示图（`materials.py`, `scripts/render_eevee52.py`, `docs/showcase_v241_*.jpg`）**：
   - `materials.py`（`BUILDER_VERSION = "2.9.3"`）：汗渍预设清除圆点雨滴噪点改为柔和贴肤汗斑；重度撕裂增加高频断丝毛边与梯纹过渡；马油清漆提高微针织法线权重（`0.00030` / `0.48`）并加入 `knit_glint` 粗糙度微调制，使 Cycles 降噪后仍清晰保留微距织纹。
   - 完成 33 镜 EEVEE Next + Cycles GPU 渲染与视觉复核（`PASS_FOR_README`），导出 3 张 SFW 高清展示拼图至 `docs/` 并更新 `README.md` 与 `releases/readme.txt`。

---

## 4. 全量验收记录（详单见 `handoff_assets/renders/v24_rework/rc_b_final4/validation_report.json`）

- **纯 Python 单元测试**：`python -B -m unittest discover -s scripts -p "test*.py" -v` → **27/27 PASS**；`python -B scripts/test_fishnet_uv.py` → **3/3 PASS**。
- **Blender 5.2.2 专项回归（最终冻结包）**：
  - `scripts/check_mmd_fit.py` → **`PASS MMD_FIT_BLENDER_ALL`**
  - `scripts/check_web.py extra` → **5 姿态 / 遮罩 JSON 调参 / 无通道拒绝 / narrow / length 全绿**
  - `scripts/check_web_upgrade.py`（`p0-1214/old` V2.4 `2.8.0` 工程）→ **`PASS UPGRADE (5, 2, 2)`**
  - `scripts/check_pmx52.py` `compat`（模型 0，帧 1/14/17/18/88/227）→ **`PASS COMPAT`**（零穿模、零鞋饰接触）
  - `scripts/render_eevee52.py` → **`PASS EEVEE52 33`**（9 预设 + 12 细节 + 6 组 EEVEE/Cycles GPU 对照，OptiX 探测失败后按规范回退至 RTX 4060 CUDA，CPU 禁用）
- **13 版本全量跨版回归（`scripts/check_dance_versions.ps1 -Package pkg20final -Batch RC20final-`）**：
  - `3.6.0`、`4.0.0`、`4.0.1`、`4.0.2`、`4.1.1`、`4.2.0`、`4.3.2`、`4.4.3`、`4.5.17`、`5.0.1`、`5.1.2`、`5.2.2`、`5.3.1` → **13/13 版本 `startup` / `install` / `motion` 全部通过（39/39 PASS）**。

---

## 5. 已知限制（如实记录）

- **`Cyrene_Silk_V32_SmoothNormals_EEVEE_v5.2_LTS.blend` 素体第二–第三趾原生自交**：实测 `000_Body` 原网格在第二趾与第三趾间（`y = -69..-77 mm`）存在 128 对皮肤自身三角面相交（负间隙 `-0.054` 至 `-0.786 mm`）。在不篡改受保护素体网格的前提下，该旧场景的人字夹趾缝不可能做到数学意义上的零穿插；`PIPING_GN_VERSION = "2.4.9"` 的对壁射线限幅已将其 `clipped_hits` 与 90° 折角数均砍半，而在趾间存在正常空气缝隙的 PMX 模型上保持 **0 穿插**。
- **本机 Blender 5.2 OptiX 驱动限制**：本机 RTX 4060 Laptop GPU 在 Blender 5.2.2 编译 `kernel_optix.ptx.zst` 时报错 `OPTIX_ERROR_INTERNAL_COMPILER_ERROR (missing implementation for PTX intrinsic optix.ptx.copysign.f32)`；所有 Cycles 测试均按 `agent.md` 严格先探测 OptiX、记录真实错误后自动切换至 CUDA GPU，并保持 CPU 禁用。

---

## 6. 常用命令（PowerShell 5.1）

```powershell
# 1. 纯 Python 单元测试
python -B -m unittest discover -s scripts -p "test*.py" -v

# 2. 重新打包双版本 ZIP（输出至 releases/）
python -B scripts/build_release.py

# 3. 全 13 版本启动 + 安装 + 动作兼容回归
$versions = '3.6.0','4.0.0','4.0.1','4.0.2','4.1.1','4.2.0','4.3.2','4.4.3','4.5.17','5.0.1','5.1.2','5.2.2','5.3.1'
.\scripts\check_dance_versions.ps1 -StartupOnly -Versions $versions
.\scripts\check_dance_versions.ps1 -Versions $versions -Package pkg20final -Batch 'Verify-'
```
