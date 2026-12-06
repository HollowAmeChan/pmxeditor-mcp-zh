---
name: pmx-physics
description: 用本地 pmx-physics 给 PMX 的裙摆或长发骨链装配物理。双马尾归入长发。比较多动作候选矩阵，两轮后导出模型副本，也可选做一次跨范围复核。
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
- 首轮以格号挑选，默认 3×3 的 B2 是中等软硬基准。打开 JSON 里的 `artifacts.stills` 比较同帧轮廓，再播放 `artifacts.comparison` 依次查看四个内置受控动作。顶膝看腿部接触，摇摆看换向滞后，旋转看展开和收回，跳跃看起落时的回弹。每格按“根”和“梢”列出硬度、阻尼和质量倍率的数值。
- 用首选格号运行 `refine`。细选围绕该格的六个根梢参数展开，奇数网格的中心格保留首选。如果第二轮满意，直接把该轮的格号传给 `apply`。
- 双马尾用 `--type long_hair`，先 `inspect` 核对两侧发束及原蒙皮。新会话默认沿用每束原骨分段，只有用户要求减少支点时才传 `--segments`、`--card-segments`。分叉延续累计骨距，各束独立。要复用旧的稀疏方案可传 `--strands sparse`。长发和裙摆共用四段动作。用户要零重力对照时传 `--gravity 0`。连续装配时将上一步导出的副本作为下一会话的输入。
- 在长发上单独调碎发时，用 `balance-cards 原会话 --pick B2 --out-session 碎发选型` 固定主发参数。可用 `--segments` 指定主段数、`--card-counts` 指定碎发三列段数。横向看分段，纵向看各束自己的挂点回正；第二轮仍用 `refine`。
- 长发首轮沿每束原骨连续保护到最后一节，各格使用相同的局部角度标尺和深度回正。三列默认梢端余量为可摆弧长的 35%、60%、85%，三行分别按深度的一次、二次、三次方渐宽。看急转和起落时弯曲有没有集中到某一节，再看根部造型和梢端摆幅。分叉继承主干曲线深度，以自己的可摆长度计位置余量。用 `--return-rate 0` 可关闭整批回正。
- 用户要调传统质量、阻尼、硬度时用 `--type long_hair --strands traditional`。以 B2 为基准，A1/C1 单独比较阻尼，A2/C2 单独比较硬度，A3/C3 单独比较质量倍率。B1、B3 用于看组合起来的差异。跟踪原蒙皮的摆幅、急折和停摆，配合四动作视频选格。
- 需要跨范围复核时，在导出前运行一次 `pmx-physics review "衣摆选型" --pick C1`，将 C1 换成第二轮所选格号。复核固定 3×3，B2 保留该选择。比较同样四个动作后，将复核轮的格号传给 `apply`，沿用上轮选择就填 B2。
- 用户委托代选时，直接看图选两轮并导出。用户想自己选时，把本轮对照媒体和可选格号交给对方，看其所选格号继续。使用新的输出 PMX 路径，最终给出可打开的模型和对应预览。
