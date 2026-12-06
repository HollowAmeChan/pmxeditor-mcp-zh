# pmx-physics

给 AI 一份 PMX、要处理的部件和希望的观感。CLI 负责解算、出片和写回，AI 读取矩阵图挑选两轮。每个会话都是一个本地目录，一条命令结束后可以由另一个进程继续。运行时使用本地文件与 Saba/Bullet。

## 安装

Windows 上使用 Python 3.10 或更新版本，安装 NumPy、SciPy 和 Pillow。裙摆后端需要 Blender 的 mmd_tools PMX 模块和带 libx264 的 FFmpeg。可用 `PMX_FORMAT_MODULE` 指定 `core/pmx/__init__.py`，用 `FFMPEG` 指定可执行文件。Windows x64 裙面解算器在 `dist/skirt-preview.exe`。[原生构建与依赖版本](../pmx_physics/backends/skirt/native/README.md)

```powershell
.\scripts\install-pmx-physics.ps1
pmx-physics doctor
pmx-physics types
```

安装器提供用户级命令与 Codex 技能。已有终端可以直接调用 `& "$env:USERPROFILE/.local/bin/pmx-physics.cmd"`。也可从任意目录以 Python 运行仓库的 `scripts/pmx_physics.py`，相对输入与输出路径均相对调用目录。

## 两轮选择

```powershell
pmx-physics inspect "角色.pmx" --type skirt
pmx-physics start "角色.pmx" --type skirt --group 0 --session "衣摆选型" --grid 3 --legs generate --follow 0.25 --horizontal knee_dense
pmx-physics refine "衣摆选型" --pick B2
pmx-physics apply "衣摆选型" --pick C2 --out "角色-衣摆试配.pmx"
```

- `inspect` 返回组号、每列骨索引、列序和开闭状态。用 `--details` 查看骨名和既有刚体。非标准命名可以传 `--chains 列表.json`，例如 `[["裙根左","裙末左"],["裙根右","裙末右"]]`。用 `--open` 保留前襟开口，用 `--closed` 闭环。
- 默认 3×3、五路并行，支持 2×2 到 4×4。每轮有各动作单片、合辑及三个时间点的带格号图片。每个动作的各格使用同一机位和倍率。第二轮围绕首选缩小参数范围，3×3 的中心格保留首选供目测对照。只提供骨架时，程序用骨位生成预览面，应用时使用原始模型。
- `--legs none` 关闭本次选型的腿碰撞，`generate` 随大腿生成碰撞代理。复用指定的既有腿部刚体可写 `--legs existing --leg-body 41 --leg-body 45`。默认大腿旋转跟随权重为零。开启时用 `--follow 0.25`，也可用 `--left-leg`、`--right-leg` 指定骨。膝高加密会在现有骨列间增加交叉 Joint，碰撞覆盖仍取决于骨距和刚体大小。
- `motions` 列出动作。默认选用本机甜茶库的抬膝、转髋和横移片段，缺少相应素材时使用内置骨动画。用 `--motion 动作A.vmd --motion 动作B.vmd` 可以比较自己的动作。默认在普通世界重力下预览；`--gravity 0` 用于零重力对照，只影响预览世界。
- 标准输出为 UTF-8 JSON。成功返回 `ok: true`；参数或解算错误返回 `ok: false`、`error` 和非零退出码。`show 会话目录` 可重读结果。先读 `artifacts.stills` 和 `artifacts.comparison`，再把所选格号传给下一条命令。`cells[].measurements` 附有位移与速度指标，用于辅助判断。
- 当前支持 **PMX 2.0**。用 `apply` 指定新文件名，按所选格的参数导出完整模型。与输出模型同盘的贴图保留相对引用，跨盘的贴图会复制到新模型旁。导出后 `show` 返回 `applied.path` 和 `next: null`。新部件类型在 `pmx_physics/profiles.py` 注册。
