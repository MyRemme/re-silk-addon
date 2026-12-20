# 项目约定

所有 Cycles 渲染（含预览、静帧、动画、补帧和回归测试）只使用 CUDA GPU。直接选择 CUDA，不进行 OptiX 试渲，禁用 CPU 渲染和 CPU 混合渲染。CUDA 不可用或渲染失败时立即停止并说明原因。

本规则优先于 [agent.md](agent.md) 中与之冲突的后端选择和试渲流程。其余项目规则继续遵守。后台版本测试启动失败即停。

从项目根目录手动启动 Blender 前，在同一 PowerShell 窗口执行 `& ./scripts/set_gpu_cache.ps1`。四模型和舞蹈多版本测试脚本会自动执行这一步。跨批次保留 `.cache/CUDA/` 和 `.cache/OptiX/`，缓存路径设置不改变渲染后端。
