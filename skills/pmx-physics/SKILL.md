---
name: pmx-physics
description: 用本地 pmx-physics 命令给指定 PMX 骨链装配物理。载入用户模型，比较多动作候选矩阵，经过两轮细调后导出模型副本。适用于 MMD 骨链物理选型、裙摆顶膝和旋转跟随。
---

# PMX 物理选型

先运行 `pmx-physics types` 查看本机支持的部件类型。Windows 上如果当前终端还没有刷新 PATH，用 `& "$env:USERPROFILE/.local/bin/pmx-physics.cmd"` 代替命令名。路径含空格时加引号。

下面是裙骨的调用示例。把文件、会话目录、骨组和格号替换为本次实际选择。

```powershell
pmx-physics inspect "角色.pmx" --type skirt
pmx-physics start "角色.pmx" --type skirt --session "衣摆选型" --group 0 --grid 3 --legs generate --follow 0.25 --horizontal knee_dense
pmx-physics refine "衣摆选型" --pick B2
pmx-physics apply "衣摆选型" --pick C2 --out "角色-衣摆调好.pmx"
```

- 从 `inspect` 的结果选对骨组和列序；开襟外衣保留前中开口。`start --help` 列出自定义骨链、腿部碰撞、大腿旋转跟随、横 J 和动作输入的细节。示例里的碰撞和跟随强度是可选项。
- 打开命令 JSON 里的 `artifacts.stills` 比较同帧各格，结合 `artifacts.comparison` 合辑观察转动和急停。逐动作查看顶膝位置、裙边是否被抬过膝盖以及停步余摆。选择跨动作表现最符合用户口味的格号，再用它启动细化轮；第二轮格号对应新矩阵。
- 用户委托代选时，直接看图选两轮并导出。用户想自己选时，把本轮对照媒体和可选格号交给对方，看其所选格号继续。使用新的输出 PMX 路径，最终给出可打开的模型和对应预览。
