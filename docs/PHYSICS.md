# 在原生 PE 中复跑一组物理参数

以下流程使用装有本插件的 PMX Editor 0.2.7.3 x64。每次运行会在指定的 PE 实例中打开模型，适合在单独的测试实例里使用。Python 客户端默认连接端口 38731；第二个实例可以在插件配置中另设端口，并令客户端环境变量 `PMX_MCP_PORT` 与之相同。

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

## 检查导出的确是物理轨迹

仓库自带的 `tests/fixtures/two-link.pmx` 是一条合成的两节骨链，有两片三角形、一个固定刚体、两个动态刚体和两条 Joint。碰撞关闭。验收脚本自行生成 89 帧动作，只在根骨写入六个旋转键。脚本用原始关节设置和双关节零角度限位各导出一次，并在两份 Fix 中检查末节骨的 89 个关键帧和姿态差。

```powershell
py -3 tests/native_fix_smoke.py --output-dir native-two-link
```

新目录中会留下输入 `drive.vmd`、原始参数的 `free.vmd` 和收紧限位的 `locked.vmd`。本机 0273 试件的每次导出都含 184 个骨键（根骨 6 个，两节各 89 个），末节局部旋转差在第 25 帧达 41.39°。这一试件用于验证参数会传递到实际烘焙结果。采集参数规律时，应另行控制总长度、总质量、驱动、预热时间和物理步长。

下图按帧重放两份原生 Fix。左侧显示链条姿态，右侧显示末端位置和末节局部旋转。前 20 帧根骨静止，期间的摆动包含重力下的初始沉降。

![原生 PE 两节骨链的关节限位对照](media/native-two-link.webp)
