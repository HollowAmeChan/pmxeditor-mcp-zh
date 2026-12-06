# PMXEditor MCP 中文版 · 0.4.0 开发版

通过 MCP 读取和编辑 PMXEditor 中的模型，在原生 VMDView 中播放动作、查看当前帧、烘焙物理，并从导出的 VMD 读取骨骼运动。插件直接在 PMXEditor 内提供服务。

需要让 AI 给模型配物理，可使用仓库里的独立命令 `pmx-physics`。当前支持裙摆，将候选在顶膝、摇摆、旋转和跳跃四个动作下排成同步矩阵。按格号选完两轮即可导出完整 PMX 副本，也可以再做一次 3×3 跨范围复核，B2 保留第二轮所选。[命令用法](docs/PMX-PHYSICS.md)

本仓库基于简体中文分支 v0.2.0-zh.1，沿用日文上游 0.2.0 的 MIT 许可证。[中文分支](https://github.com/zhangyan453/pmxeditor-mcp-zh) · [日文上游](https://github.com/chiqurjin/PMXEditor_MCP_Plugin)

> PMXEditor 是 極北P (kkhk22) 的著作物。本插件是**非官方**插件，与 PMXEditor 作者无关，请勿向 PMXEditor 作者反馈本插件的问题。

## 本分支改了什么

- 中文上游翻译了原有 52 个 MCP 工具描述和 259 条参数描述，保留了英文工具名和参数名。
- `capture_viewport` 改为用 Win32 `PrintWindow` 抓取 PmxView 窗口。PMXEditor 0254e 的 `IPXPmxViewConnector` 没有上游使用的 `GetClientImage()`，这样截图也不会混入编辑器面板。
- 0.2.1 加入 4 个 VMDView 工具，支持载入动作、播放、停止及查询窗口状态。
- 0.3.0 在原有 56 个工具上新增 6 个。可以批量修改刚体和 Joint，读取和定位预览帧，导出 PE 原生物理 Fix，并查询 VMD 文件里的骨轨道和关键帧。
- 0.3.1 支持五个独立 PE 并行验证。随附的三节无碰撞试件还可以在一次原生 Fix 中计算五组关节参数，导出后离线核对每一节。[复跑命令与实测](docs/PHYSICS.md)
- 0.4.0 将同类验证封装为 `preview_bake_cases`。传入源 PMX、动作和一份参数清单，原生 PE 一次 Fix 即可返回各组的骨骼轨道。[批量验证用法](docs/PHYSICS.md)
- 当前 `dist/PmxMcpPlugin.dll` 用 0273 SDK 编译。中文上游在 0254e（PEPlugin 0.0.8.4）验证过原有工具，本版 DLL 和新增预览功能在 0254e 上尚待验证。

## 功能

共有 63 个 MCP 工具。同一 PMX、同一 VMD 的独立参数组默认通过 `preview_bake_cases` 一次提交。直接编辑模型时，可用 `list_bodies` 或 `list_joints` 读取完整参数，再用 `set_physics_batch` 提交修改。

- 模型信息、PMX 文件头、打开/保存、撤销/重做
- 骨骼（含 IK、追加变形、固定轴、局部坐标系）
- 顶点、面、材质
- 表情及其各类偏移
- 显示枠
- 刚体、Joint、SoftBody（PMX 2.1）
- 当前选择、相机、视口截图
- 原生 VMDView 动作预览、时间轴、物理 Fix 与 VMD 骨关键帧读取

MCP 客户端收到中文描述。完整参数见[工具参考](docs/TOOLS.md)。

## 安装

已验证环境为 Windows、PMXEditor 0273 x64 和 .NET Framework 4.8。

1. 复制 [dist/PmxMcpPlugin.dll](dist/PmxMcpPlugin.dll) 到 PMXEditor 安装目录的 `_plugin\User\`。
2. 启动 `PmxEditor_x64.exe`。插件随编辑器启动，并在 DLL 旁生成 `PmxMcpPlugin.json`。
3. 客户端连接默认地址 `http://127.0.0.1:38731/mcp`。

Trae 手动配置：

```json
{
  "mcpServers": {
    "pmx-editor": {
      "url": "http://127.0.0.1:38731/mcp"
    }
  }
}
```

Claude Code：

```bash
claude mcp add --transport http pmx-editor http://127.0.0.1:38731/mcp
```

PMXEditor 必须先运行，MCP 客户端才能连接。

## 从源码构建

```powershell
pwsh -NoProfile -File .\build.ps1 -PmxEditorPath $env:PMXEDITOR_PATH -Install
```

先将 `PMXEDITOR_PATH` 环境变量设为 PE 安装目录。`-Install` 会把编译结果复制到 `_plugin\User`，重启 PMXEditor 后生效。构建时引用本机的 PMXEditor DLL。

## 使用示例

接入 MCP 后可以直接用自然语言下指令，例如：

- “告诉我当前模型的骨骼和材质数量。”
- “列出左腕骨骼的父级、可旋转标志和变形顺序。”
- “把材质 3 的 diffuse 改成红色，边缘变细。”
- “把相机转到正面，截一张图。”
- “列出衣摆刚体的质量、线性阻尼和角阻尼。”

工具名保持英文，例如 `list_bones`、`set_bone`、`capture_viewport`。

## 预览与烘焙物理

打开带骨骼和顶点的模型，把 VMD 的绝对路径传给 `preview_load_vmd`。它用模型当前的编辑状态打开 VMDView，修改参数后再次载入动作即可刷新。用 `preview_play` 播放、`preview_stop` 停止，或用 `preview_status` 查询窗口是否打开。

`preview_get_frame` 从原生时间轴读取帧号。暂停后，用 `preview_seek_frame` 传入目标 `frame` 即可前后定位。普通预览中，刚体状态取决于此前逐帧播放的历史。要反复检查动作中同一帧的物理姿势，可先开启 VMDView 的「物理演算」，用 `preview_export_fix` 生成固定回放和一份新的 VMD，再用 `list_vmd_bone_tracks` 和 `read_vmd_bone_keys` 对照源动作与结果。

命令行入口连接已启动的 PE，打开模型并用指定动作重算 Fix。以下命令可在仓库根目录使用随附试件直接运行，输出文件名须为新文件。可选的 `--parameters` 接受与 `set_physics_batch` 相同的 JSON 对象。[烘焙脚本](scripts/pe_bake.py) · [物理测试说明](docs/PHYSICS.md)

```powershell
py -3 .\scripts\pe_bake.py .\tests\fixtures\three-link.pmx .\tests\fixtures\three-link-drive.vmd .\baked.vmd
```

### 用随附模型验证

在用于测试的 PE 实例中开启 VMDView 物理。以下命令生成测试动作和两份物理结果，随后用相同动作验证前跳、后跳、播放中帧号推进和暂停后帧号保持。默认连接端口为 `38731`，可用环境变量 `PMX_MCP_PORT` 选择测试实例。[三节可动骨模型](tests/fixtures/three-link.pmx)

```powershell
$caseDir = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
py -3 .\tests\native_fix_smoke.py --output-dir $caseDir
py -3 .\tests\preview_timeline_smoke.py .\tests\fixtures\three-link.pmx (Join-Path $caseDir drive.vmd)
```

## 配置与安全

`PmxMcpPlugin.json` 会在 DLL 旁生成，字段如下：

```json
{
  "host": "127.0.0.1",
  "port": 38731,
  "path": "/mcp",
  "token": "",
  "allowWrite": true,
  "allowFileAccess": true,
  "logFile": ""
}
```

- 默认只监听 `127.0.0.1`，不对外网开放。
- `token` 为空时不校验 `Authorization`；需要时请设置 Bearer token。
- `allowWrite` 控制模型编辑，以及预览的载入、播放、停止、定位和启动 Fix。`allowFileAccess` 控制模型和动作文件读写、Fix 导出与任务查询。仅查询窗口和时间轴无需文件权限。
- AI 可能覆盖现有 PMX 文件，操作前请备份；建议先另存为，再覆盖原文件。
- 一次只能打开一个模型；截图需要 PmxView 窗口可见。

## 目录结构

```text
.
├─ src/PmxMcpPlugin/       插件源码（C#）
├─ dist/PmxMcpPlugin.dll   编译产物
├─ docs/                   上游文档与安装手册
├─ scripts/pe_bake.py      连接运行中的 PE 并烘焙模型与动作
├─ tests/                  MCP 冒烟测试脚本
├─ build.ps1               构建/安装脚本
├─ README.upstream.md      上游原始说明（日文/英文）
├─ LICENSE                 MIT 许可证
└─ NOTICE                  版权、非官方声明与再分发说明
```

## 许可证与致谢

- 本仓库及上游代码采用 [MIT License](LICENSE)。
- 上游项目：[chiqurjin/PMXEditor_MCP_Plugin](https://github.com/chiqurjin/PMXEditor_MCP_Plugin)
- PMXEditor：極北P (kkhk22)。本仓库不包含、不转发 `PmxEditor*.exe`、`PEPlugin.dll`、`SlimDX.dll` 等 PMXEditor 本体文件。
- MCP（Model Context Protocol）：<https://modelcontextprotocol.io/>

本分支的汉化与兼容性改动同样以 MIT 许可证发布。再分发时请保留 `LICENSE` 和 `NOTICE`，并保留“非官方插件”的声明。

## 上游文档

- [上游 README（日文/英文）](README.upstream.md)
- [架构说明](docs/ARCHITECTURE.md)
- [工具参考](docs/TOOLS.md)
- [安装手册（PDF）](docs/INSTALL-MANUAL-ja.pdf)
