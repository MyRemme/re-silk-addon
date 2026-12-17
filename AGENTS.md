# 项目约定

执行本项目任务时遵守 [agent.md](agent.md) 的渲染规则。每次 Cycles 渲染先试 OptiX，失败后才用 CUDA。禁用 CPU 渲染，二者都不可用就停止并说明原因。后台版本测试启动失败即停。
