# RE 丝袜预设 V2.1 (Blender Add-on)

跨 **Blender 3.6 – 5.2+** 的一键丝袜套用插件，内置 `RE_丝袜预设V2` 着色器与 `RE_丝袜真实物理应变驱动` 主曲率几何节点，专为 MMD / 角色素体打造。

- **作者**：MyRemme
- **B 站主页**：https://space.bilibili.com/1746890498
- **开源仓库**：https://github.com/MyRemme/re-silk-addon

---

## 效果展示

<p align="center">
  <img src="docs/showcase_1.jpg" alt="效果展示 1" width="46%" />
  &nbsp;&nbsp;
  <img src="docs/showcase_2.jpg" alt="效果展示 2" width="46%" />
</p>

---

## v2.1 更新内容

- **全新逐切片 2D 紧身连指包裹算法**：替代旧版 3D 凸包方案，横向平滑跨过趾缝消除五指袜感，纵向严格贴合脚背到五趾的自然轮廓（实测多套真实 MMD 素体脚趾外轮廓贴合中位间隙 `0.72–0.78 mm`，彻底消除鼓包与脚趾/趾甲/脚底穿模）。
- **纯四边网格脚尖帽**：使用 `grid_fill` 四边网格封口替代高价单点三角扇，脚尖最大顶点价降至 `4`，彻底消除正面星芒极点与法线捏褶。
- **凹坑单向拉平与切口边长规整化**：自动合并切口退化窄边并细分过长边，平滑消除脚背接缝台阶、小趾外侧 V 型折痕与局部凹坑（最大折角全部 `< 40°`）。
- **骨骼摆姿 / 形态键 / Corrective Smooth 兼容**：支持带 Shape Keys 的 MMD 合并素体（仅在丝袜副本烘焙当前形态键，无损保留原素体）；新增评估空间二轮防穿模校准与脚趾三角面重心权重传递；自动保护无遮罩 `CorrectiveSmooth` 不收缩脚尖。
- **EEVEE 透明排序修复**：自动按 Blender 版本关闭半透明背面重叠排序（4.2–5.x `use_transparency_overlap` / 3.6–4.1 `show_transparent_back`），消除 EEVEE 脚底黑块三角排序伪影。
- **跨版本兼容验证**：已在 Blender **5.2.2 / 4.2.0 / 3.6.0** 上通过 5 套不同作者真实 `.pmx` 素体（静息 + 摆姿）共 30 组回归测试。

---

## 安装教程

请前往 [Releases](https://github.com/MyRemme/re-silk-addon/releases) 或本仓库 `releases/` 目录下载对应版本的安装包：

### 1. Blender 4.2 – 5.x（使用 `re_silk_addon_v2.1_blender4.2_5.x.zip`）
1. 打开 Blender → 顶部菜单 **编辑 → 偏好设置 → 获取扩展**。
2. 点击右上角向下的小箭头 `▾` → **从磁盘安装…**，选中 `re_silk_addon_v2.1_blender4.2_5.x.zip` 安装（也可以直接把 `.zip` 拖进 Blender 窗口松手安装）。
3. 装完自动启用，在 3D 视口按 `N` 键，右侧边栏即可看到 **「RE 丝袜」** 面板。

### 2. Blender 3.6 – 4.1（使用 `re_silk_addon_v2.1_blender3.6_4.1.zip`）
1. 打开 Blender → 顶部菜单 **编辑 → 偏好设置 → 插件**。
2. 点击右上角 **安装…**，选中 `re_silk_addon_v2.1_blender3.6_4.1.zip` 点安装插件。
3. 勾选 **RE 丝袜预设 V2.1** 启用，回到 3D 视口按 `N` 键即可在右侧边栏看到 **「RE 丝袜」** 面板。

---

## 使用方法

- **物体模式**：选中腿部或素体模型，点击 **「复制外层并套丝袜（保留素体）」**（推荐）；也可以手动复制腿部模型后点击 **「一键套到选中模型」**。
- **编辑模式**：选中腿部+脚部网格面后，点击 **「一键分离腿部并套丝袜」**。
- 面板支持实时切换 **黑丝 60D / 白丝 15D / 主曲率热力图**、快速调节 **及膝袜 / 过膝大腿袜 / 连裤袜** 与丹尼尔厚度（15D–100D），以及 EEVEE / Cycles 渲染器一键同步。

---

## 从源码打包

```bash
python scripts/build_release.py
```

脚本会在 `releases/` 下生成对应 Blender 4.2–5.x 与 Blender 3.6–4.1 的两份安装包。

## 许可证

本项目采用 **GPL-3.0-or-later** 许可证发布。
