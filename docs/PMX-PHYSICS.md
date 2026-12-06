# pmx-physics

给 AI 一份 PMX、要处理的部件和希望的观感。CLI 负责解算、出片和写回，AI 读取矩阵图挑选两轮。每个会话都是一个本地目录，一条命令结束后可以由另一个进程继续。运行时使用本地文件与 Saba/Bullet。

## 安装

Windows 上使用 Python 3.10 或更新版本，安装 NumPy、SciPy 和 Pillow。两个后端共用 Blender 的 mmd_tools PMX 模块和带 libx264 的 FFmpeg。可用 `PMX_FORMAT_MODULE` 指定 `core/pmx/__init__.py`，用 `FFMPEG` 指定可执行文件。Windows x64 解算器位于 `dist/`。[原生构建与依赖版本](../pmx_physics/backends/skirt/native/README.md)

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

长后发、单马尾和双马尾使用 `long_hair` 类型。要连续调两个部件，把上一部件导出的 PMX 作为下一会话的输入。下面用已定稿的裙摆模型开始双马尾选型，四段驱动与裙摆相同。

```powershell
pmx-physics inspect "角色-衣摆试配.pmx" --type long_hair
pmx-physics start "角色-衣摆试配.pmx" --type long_hair --group 0 --gravity 0 --session "双马尾选型"
pmx-physics refine "双马尾选型" --pick B2
```

按 `inspect` 返回的组号选择两侧发束。显式指定骨链时，把每束写成一行从根到梢的数组传给 `--chains`。默认 `--strands sparse` 保留每束原骨与蒙皮，沿原骨选取物理支点。每条主束默认 5 段，附属细束默认 3 段，可用 `--segments` 和 `--card-segments` 指定。两处支点间的原骨随上游旋转，各束可以交错。

根梢参数按原始静止姿势下相邻骨头的距离插值。从固定挂点沿父子骨逐边累加，两侧主束与附属分支共用整组选区的最长路径归一化。分支沿用分叉处的深度，短枝可以提前结束。即使末端骨不绑刚体，有真实骨头坐标的末端也计入。要复现自定义固定挂点，可用 `--depth-pins` 传入所有固定根的骨号。分叉处给同一父级直接带动的子段分配相同的实际刚体质量。第一轮按原蒙皮发根、中段、发梢的四动作轨迹选取九格。需要在普通重力下抵抗下坠时可加 `--lift-support`。历史的逐骨装配可选 `--strands independent`，带相邻束横向约束的装配可选 `--strands linked`。已有会话沿用原设置。

看旋转减速时各束散开的方向和收回的时机，以及跳跃落地后的回摆。`--gravity 0` 表示预览世界零重力，`--gravity 98` 可以比较普通世界重力。PMX 的世界重力由播放器设置。

第二轮满意时，直接用 `apply` 导出。如果想看选中参数以外更宽的范围，可以在导出前加一次 `review`。例如，第二轮选中 C1，运行下面的第一条命令。复核始终为 3×3，B2 原样保留第二轮 C1，其他八格提供跨范围对照。四个动作与前两轮相同。若最后仍偏好原选择，导出复核轮的 B2。

```powershell
pmx-physics review "衣摆选型" --pick C1 --workers 5
pmx-physics apply "衣摆选型" --pick B2 --out "角色-衣摆复核.pmx"
```

- `inspect` 返回组号、每列骨索引、列序和开闭状态。用 `--details` 查看骨名和既有刚体。非标准命名可以传 `--chains 列表.json`，例如 `[["裙根左","裙末左"],["裙根右","裙末右"]]`。用 `--open` 保留前襟开口，用 `--closed` 闭环。
- 默认 3×3、五路并行。首轮在模型上试算 16 组参数，按四个动作中整裙和下摆的轮廓差异选出 9 组，B2 固定为中等软硬的对照。也支持 2×2 和展示全部 16 组的 4×4。动作几乎静止或使用旧版预览器时回退到预置组合，JSON 的 `selection.method` 会记录选择方式。
- 候选只用 A1、B2 等格号标识。每格的“根”和“梢”两行显示硬度、阻尼和质量倍率的实际设置。三项都按各列实际骨长线性插值，单段骨链取根值。硬度调节关节的活动范围和复位弹簧，阻尼调节刚体的移动和旋转衰减。若质量倍率根部为 `0.9×`、梢端为 `3.6×`，表示该列的倍率逐段升高。每段的实际质量还取决于段长和邻列间距。
- 细选轮以首选格的六个根梢参数为基准，在附近比较软硬、收摆快慢、轻重和腰部或裙边的支撑。使用奇数网格时，中心格保留首选供同帧对照。每轮都有各动作单片、合辑和三个时间点的截图。各格共用同一机位和倍率。只提供骨架时，程序用骨位生成预览面，应用时使用原始模型。
- `--legs none` 关闭本次选型的腿碰撞，`generate` 随大腿生成碰撞代理。复用指定的既有腿部刚体可写 `--legs existing --leg-body 41 --leg-body 45`。默认大腿旋转跟随权重为零。开启时用 `--follow 0.25`，也可用 `--left-leg`、`--right-leg` 指定骨。膝高加密会在现有骨列间增加交叉 Joint，碰撞覆盖仍取决于骨距和刚体大小。
- 默认用**顶膝、摇摆、旋转、跳跃**四个内置受控动作测试同一组参数。顶膝看腿与布面的接触，摇摆看左右换向时的滞后，旋转看下摆展开和收回，跳跃看起落时的回弹。用 `motions` 可查看动作列表。默认在普通世界重力下预览，`--gravity 0` 用于零重力对照，只影响预览世界。
- 每段内置 VMD 按模型骨架生成一次，保存在会话的 `drives/` 目录。在 PE 中可直接加载 `compared[].vmd` 给出的文件，复播相同的驱动动作。
- 标准输出为 UTF-8 JSON。成功返回 `ok: true`；参数或解算错误返回 `ok: false`、`error` 和非零退出码。`show 会话目录` 可重读结果。先读 `artifacts.stills` 和 `artifacts.comparison`，再把所选格号传给下一条命令。`cells[].measurements` 附有位移与速度指标，用于辅助判断。
- 当前支持 **PMX 2.0**。用 `apply` 指定新文件名，按所选格的参数导出完整模型。与输出模型同盘的贴图保留相对引用，跨盘的贴图会复制到新模型旁。导出后 `show` 返回 `applied.path` 和 `next: null`。新部件类型在 `pmx_physics/profiles.py` 注册。

## 碎发与主发

对已有的 `sparse` 长发会话，用 `balance-cards` 固定当前轮某一格的主发参数，另开碎发选型。主发段数默认沿用原会话，也可显式指定。

```powershell
pmx-physics balance-cards "双马尾选型" --pick B2 --segments 19 --card-counts 3 8 15 --out-session "碎发选型"
pmx-physics refine "碎发选型" --pick B2
pmx-physics apply "碎发选型" --pick B2 --out "角色-碎发试配.pmx"
```

橙色为原蒙皮碎发，灰蓝为主发。列改变碎发物理段数，行改变回正强度。第一行默认保留原纵向弹簧。默认 `position` 模式为各段质心增加三轴位置弹簧，使它在自己的挂点坐标中回到原位置，各段保持自由旋转。正倍率以同深度主段的名义回弹频率为参考，刚度等于该段最终质量乘以目标角频率的平方。也可用 `--recovery-mode angular` 仅比较原纵向关节的角弹簧。第一轮用 `--recoveries` 指定三档，第二轮围绕所选格细调。

两种碎发模式都保留原蒙皮、原骨父级与发根位置。每束的物理解算从其直接父骨上的无碰撞运动学挂点取动画姿态，旋转由碎发自身解算，各节骨头的位置继续随原父骨。主发与碎发通过骨架继承挂点位置，碎发刚体独立于主发动力链。

### 按深度比较摆角和回正

`--strands depth` 在同一批主发和碎发上独立比较摆角限位和挂点回正。下列两次选型共用原始骨架、分段、胶囊比例和四段驱动。第一条只改变角限，第二条加入回正对照。

```powershell
pmx-physics start "角色.pmx" --type long_hair --group 0 --strands depth --gravity 0 --return-rate 0 --max-angle 48 --grid 2 --session "只开角限"
pmx-physics start "角色.pmx" --type long_hair --group 0 --strands depth --gravity 0 --max-angle 36 --return-rate 5 --session "角限与回正"
```

四格依次为 6°、12°、24°、48°。九宫格从左至右为摆角放开、恒定角限、深度角限，从上至下为关闭回正、恒定回正、深度回正。默认两类发束各取最多 12 段，胶囊半径为该段胶囊总长的 0.16 倍。可用 `--segments`、`--card-segments` 和 `--radius-ratio` 单独控制。每格保留相同的扭转范围，关闭原纵向关节的角弹簧。

- **深度**沿静止骨架从固定点累加骨头间的距离，用选区最长路径归一化。每个关节读取所控边末端的深度。分支继承分叉处的深度，提前结束的短枝只走曲线的一部分。
- **角限**用 `--max-angle` 乘以深度曲线的数值系数，写入关节局部 X、Z 摆轴。默认深度 0 处的系数为 0.15，深度 0.82 达到 1，再逐渐放宽，到 0.92 完全放开。恒定角限取同一曲线深度 0 的角度。用 `--angle-curve` 传入 JSON 节点数组，例如 `[[0,0.15],[0.8,1],[0.92,"free"],[1,"free"]]`。和 `"free"` 相邻的过渡段向 180° 插值。PMX 逐轴限制，合成摆角和快速运动中的实测角度可能更大。
- **回正**给各段质心添加朝自身动画挂点参考位置的弹簧。刚度等于该段实际质量乘以 `--return-rate` 的平方，再乘以深度系数。默认从根部 1 线性减至梢端 0，可用 `--return-curve` 传入自定义系数，例如 `[[0,1],[0.5,0.7],[1,0]]`。MC2 的 Angle Restoration 作用于骨段方向，这里的 PMX 实现作用于质心位置。
