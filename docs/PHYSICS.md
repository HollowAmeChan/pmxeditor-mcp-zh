# 在原生 PE 中复跑一组物理参数

以下流程使用装有本插件的 PMX Editor 0.2.7.3 x64。Python 客户端默认连接端口 38731，专用工作实例可通过 `--port` 或 `PMX_MCP_PORT` 指定。

## 批量验证入口

同一 PMX 和驱动 VMD 的独立物理参数组，优先整批交给 `preview_bake_cases`。每组使用模板里的原始刚体和 Joint 索引，可以同时改多个部位。工具在内存里复制各组的物理骨和蒙皮，保留共同的驱动骨，再调用一次原生 Fix。主编辑窗口可以继续保留正在编辑的模型，VMDView 会切换到本次测试预览。

在仓库根目录可直接用随附的三节模型、动作和五组参数运行：

```powershell
py -3 scripts/pe_validate.py tests/fixtures/three-link.pmx tests/fixtures/three-link-drive.vmd tests/fixtures/three-link-cases.json validation-run --port 38871
```

第四个参数是新的输出目录。结果包含 `packed.vmd` 和 `report.json`。报告的 `tracks` 按“实验名 → 原骨名 → VMD 轨道名”索引；用对应的轨道名调用 `read_vmd_bone_keys` 即可提取指定帧的数据。实验名可以使用中文和空格。下面的 Python 示例把同一 PMX 的基线和一组末端改动一次提交。

```python
from scripts.pe_validate import validate_cases

report = validate_cases(
    "tests/fixtures/three-link.pmx", "tests/fixtures/three-link-drive.vmd",
    {"原始参数": None, "加重末端": {"bodies": [{"index": 3, "mass": 0.08}]}},
    "mass-comparison", port=38871,
)
print(report["tracks"]["加重末端"]["boneC"])
```

适合打包的模板包括单链、分叉和带横向 Joint 的多列骨链。各组可以修改质量、阻尼、关节角度、位移范围及弹簧等。校验使用每个样例实际占用的碰撞组和过滤设置；可能使模板刚体发生接触的组合会返回具体原因。含 IK、追加变形、外部亲、形态或软体的模型，以及显式驱动了待复制物理骨的 VMD，使用独立 PE 运行。各组报告中的 `track_stats` 区分有显式关键帧的骨，以及仅跟随父骨、键数为零的末端探针。

在原生 PE 0.2.7.3 的逐帧对照中，三节骨链的 25 组质量和限位组合共 6,675 个动态骨键，全部位移和四元数与独立烘焙相同。另一段 241 帧动作分别用于六节单链和三列六节、列间有横向 Joint 的试件；四个参数组逐值复核通过。可复用以下验收脚本，它需要一个专用测试实例来制作独立对照。

```powershell
$env:PMX_MCP_PORT = "38871"
py -3 tests/packed_cases_smoke.py validation-check
```

## 导出一个实验条件

在仓库根目录运行以下命令。先用模型自带参数烘焙一次，再用 JSON 中的物理参数烘焙同一段动作。输出应位于已有目录，两个文件名都应为新文件。

每个 PE 实例只有一个当前模型和一个预览动作。多个客户端可以同时读回结果；并行跑不同参数组时，每组使用各自的 PE 实例和端口。在同一实例上按顺序完成各组烘焙。

```powershell
py -3 scripts/pe_bake.py model.pmx turn.vmd baseline.vmd
py -3 scripts/pe_bake.py model.pmx turn.vmd variant.vmd --parameters variant.json
```

JSON 中的索引来自当前 PMX。以下示例只改一颗刚体和一条 Joint。用 `list_bodies` 或 `list_joints` 并指定 `include_parameters: true` 即可查看原值。

```json
{
  "bodies": [{"index": 1, "mass": 0.03, "rotation_damping": 0.8}],
  "joints": [{"index": 0, "angle_low": [0, 0, -0.4], "angle_high": [0, 0, 0.4]}]
}
```

`set_physics_batch` 在一份模型快照中应用全部修改，验证成功后才提交到编辑器。脚本直接拿编辑中的快照加载动作并重算 Fix，源 PMX 保留磁盘上的原值。两个实验条件分别从同一份 PMX 重新打开。

## 读取结果

先对导出的 VMD 调用 `list_vmd_bone_tracks`，取得文件中实际存在的骨名、键数和帧范围。再按骨名、帧号调用 `read_vmd_bone_keys`。默认每页 256 条；继续读取时传上一页的 `next_cursor`。用原始输入 VMD 调同一工具，可以辨认哪些轨道由 PE 烘焙生成。

读出的 XYZ 是该骨的局部平移偏移，XYZW 是 VMD 保存的局部四元数。计算两种参数下某帧的旋转差时，先把两组四元数归一化，再计算 `2 × acos(clamp(abs(dot(q1, q2)), 0, 1))`。跟踪连续旋转时应处理相邻帧四元数正负号。测量世界空间末端时，还要应用 PMX 的静止骨长、父子变换和该模型使用的变形规则。可用关闭二次物理的播放器重放 Fix，再逐帧采样原网格上的同一顶点。

`preview_seek_frame` 适合定位画面。带历史状态的物理比较应从相同初始条件重算整段。VMDView 的物理演算需开启。Fix 工具使用 PE 0.2.7.3 自带的日文菜单和系统另存窗口；遇到未识别的模态对话框时，客户端可通过同一 `job_id` 查看提示。CLI 超时只表示客户端停止等待，可以继续轮询任务。

## 三节骨分别怎样运动

随附试件有一个固定根和近、中、末三节可动骨。输入 VMD 只在根骨写六个旋转键，导出后每节可动骨各有 89 个键。分别用默认关节限位和零角度限位烘焙，近、中、末三节的最大局部旋转差依次为 63.09°（第 31 帧）、47.01°（第 47 帧）和 23.57°（第 3 帧）。前 20 帧根骨静止，早期差异包含默认重力下的初始沉降。图中自由端取末段同一个蒙皮顶点。[测试模型](../tests/fixtures/three-link.pmx) · [根骨动作](../tests/fixtures/three-link-drive.vmd)

![近端、中段、末段的转角和自由端间距](media/native-three-link.webp)

## 同一动作下五组无碰撞参数，一次 Fix

五链试件有五套独立的锚点、刚体和 Joint，全部跟随同一个动画根。可动骨各自命名为 `freeA…C`、`lockedA…C` 等。PE 一次计算五组限位并导出 1,341 个键（固定根 6 个，15 根动态骨各 89 个）。这个预制试件可直接用于限位示范。测试有横向 Joint 的布条时，批量验证入口会将整块布条连同内部约束复制给每组。测试实际碰撞时，在独立 PE 中保留每组的碰撞环境。[五链模型](../tests/fixtures/three-link-five-cases.pmx) · [参数表](../tests/fixtures/three-link-cases.json)

```powershell
$f = "tests/fixtures"
$env:PMX_MCP_PORT = "38871"  # 改为运行中测试实例的端口
py -3 scripts/pe_bake.py "$f/three-link-five-cases.pmx" "$f/three-link-drive.vmd" packed.vmd
```

改限位后，运行 `py -3 tests/fixtures/build_three_link.py --cases cases.json --output sweep.pmx` 生成新试件。以下命令用五份独立烘焙结果作参照，逐节复核刚才的 `packed.vmd`。校验直接从磁盘读回数据。

```powershell
py -3 scripts/pe_bake_batch.py "$f/three-link.pmx" "$f/three-link-drive.vmd" "$f/three-link-cases.json" serial --ports 38871
py -3 tests/native_fix_smoke.py --verify-dir serial --drive "$f/three-link-drive.vmd" --verify-packed packed.vmd
```

## 五个 PE 同时验证

在仓库根目录运行以下命令。启动器从本机安装中复制 PE 运行库和内置绘图资源，各实例使用独立的插件配置、进程和端口。默认端口为 38871 到 38875，可用 `-Ports` 指定其他空闲端口。每个任务从磁盘重新打开模型，避免继承上一组的编辑或模拟状态。

```powershell
$pool = Join-Path $env:LOCALAPPDATA "PmxMcpWorkers"
./scripts/pe_workers.ps1 -PmxEditorPath "C:\Tools\PmxEditor_0273" -PoolPath $pool
$f = "tests/fixtures"
py -3 scripts/pe_bake_batch.py "$f/three-link.pmx" "$f/three-link-drive.vmd" "$f/three-link-cases.json" parallel --ports 38871 38872 38873 38874 38875 --compare-with serial
./scripts/pe_workers.ps1 -PoolPath $pool -Stop
```

其中 `--compare-with serial` 读取前一步生成的参照目录，按整个 VMD 文件比对 SHA-256。首次独立烘焙时可省略该选项。每个输出目录的 `batch.json` 记录任务使用的端口、起止时间、关键帧数、哈希和分阶段耗时。

| 同一段 89 帧动作、五组关节限位 | 三轮整批耗时（秒） | 中位数 |
| --- | --- | --- |
| 单实例，五次 Fix | 5.16 / 5.51 / 6.01 | 5.51 秒 |
| 五个实例各做一次 Fix | 3.95 / 4.10 / 4.13 | 4.10 秒 |
| 单实例、五条独立链做一次 Fix | 1.03 / 1.08 / 1.05 | 1.05 秒 |

测试在本机原生 PE 0.2.7.3 x64 完成，先预热再轮换执行次序。计时从分派任务到 VMD 写盘及结果收集，包含 CLI 启动，PE 工作者已就绪。五实例组另含对参照文件计算哈希的开销。五链单次烘焙约为逐组串行的 5.25 倍速度。每轮 1,335 个动态骨关键帧的本地位移和四元数均逐值相等。单实例逐组导出时，原生保存耗时中位数为 0.65 秒，物理重算为 0.09 秒。把五个短试件放入一次导出对这组输入最省时间。

## 五种末端质量 × 五种关节限位

工作进程启动后，下列命令让五个 PE 分别设置末端刚体质量为 0.012、0.020、0.030、0.050、0.080。每个 PE 在一次 Fix 中计算五种限位。加上 `--serial-control` 会再运行 25 个独立串行对照，并将每节骨的全部局部变换与它们核对。

```powershell
py -3 scripts/pe_three_link_sweep.py first-sweep --split --ports 38871 38872 38873 38874 38875 --serial-control
py -3 scripts/pe_three_link_sweep.py repeat-sweep --split --ports 38871 38872 38873 38874 38875 --compare-with first-sweep/serial
```

本机这轮的并行烘焙耗时 5.10 秒，25 次串行烘焙耗时 30.00 秒。五份并行烘焙覆盖 6,675 个动态骨关键帧，每个键的三维位移和四元数都与相应的串行结果相等。输出目录中的 `sweep.json` 包含各条件的最大误差、键数和耗时。

同一动作下，这 25 条无碰撞试链也可以共用一个根，一次 Fix 全算完。在一个已启动的工作实例上运行：

```powershell
py -3 scripts/pe_three_link_sweep.py one-sweep --ports 38871 --compare-with first-sweep/serial
```

默认单次 Fix（也可显式指定 `--one-fix`）会在结果目录生成含 75 根动态骨的 PMX、一个烘焙 VMD 和逐条件对照。三次烘焙耗时 1.443、1.457、1.367 秒，随后从磁盘读回并核对 25 份串行对照约需 0.016 秒。三轮中每一个动态骨键的三维位移和四元数都和各自的串行对照相等。对于共用动作且能够完全隔离的试链，这比启动多份原生保存对话框更快。
