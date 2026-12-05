# Changelog

## 0.4.0 开发版（未发布）

- 增加第 63 个 MCP 工具 `preview_bake_cases`，用同一模板 PMX 和驱动 VMD，一次烘焙多组独立物理参数。结果提供每组从原骨名到输出轨道的映射。
- 新增 `scripts/pe_validate.py` 命令行和可导入的 Python 函数。内置 25 组研究脚本默认一次 Fix，显式传 `--split` 可使用多个工作进程。[调用示例](docs/PHYSICS.md)

## 0.3.1 开发版（未发布）

- 增加独立 PE 工作进程池和批量烘焙命令，支持每个端口同时执行一个实验条件，并与串行输出核对 SHA-256。
- 原生 Fix 查询支持等待完成通知，导出结果提供重算、保存和校验耗时。CLI 继续兼容 0.3.0。
- 默认物理夹具为固定根加三节可动骨。无碰撞试件可将五组限位或全部 25 组质量与限位组合放进一次 Fix，验收覆盖每节每帧的位移和旋转。[实验说明与动图](docs/PHYSICS.md)

## 0.3.0 开发版（未发布）

- MCP 工具从 56 个增至 62 个。`set_physics_batch` 支持按索引在一次编辑里修改多颗刚体与多条 Joint。已有的 `list_bodies`、`list_joints` 加入 `include_parameters`，可在同一页比较完整参数。
- `preview_get_frame` 读取原生 VMDView 的当前帧、播放状态与可定位范围。`preview_seek_frame` 在暂停时前后定位。使用 PE 0.2.7.3 的 0–45 帧动作实测了跳到 30、11、45、0 帧，播放中连续读到 0、2、4 帧，停止后保持在第 4 帧。
- `preview_export_fix` 调用 VMDView 的原生物理 Fix，异步另存为新的 VMD，并通过任务编号查询结果。`list_vmd_bone_tracks` 汇总文件内的骨轨道，`read_vmd_bone_keys` 按骨名和帧号读取实际写入的局部位移及四元数。
- 新增命令行烘焙入口和双节物理测试模型，支持在同一模型、同一动作上对比关节自由与锁定时的骨关键帧。[烘焙脚本](scripts/pe_bake.py) · [测试模型](tests/fixtures/two-link.pmx) · [实机回归](tests/native_fix_smoke.py)
- 多个 MCP 客户端可以同时查询同一实例。命令行脚本重新连接或关闭自己的会话时，已有客户端可以继续查询其 Fix 任务。

## 0.2.1 开发版（未发布）

- 从中文上游 v0.2.0-zh.1 的 52 个工具扩充到 56 个，增加 `preview_load_vmd`、`preview_play`、`preview_stop`、`preview_status`。
- 用 PMXEditor 0273 SDK 编译插件，并在 0273 原生 VMDView 中验证两个动作的载入、播放、停止和窗口状态。0254e 的已知兼容性来自中文上游版本，本次新增功能在该版本尚待验证。
- 新增动作预览冒烟测试 `tests/preview_smoke.py MODEL MOTION [MOTION...]`。客户端默认连接 `38731`，可使用 `PMX_MCP_PORT` 指定其他端口。

## 0.2.0 - 2026-08-30

PEPlugin が触れるモデル要素を、ひととおり道具にしました。ツールは 18 個から 52 個へ。

追加:

- **頂点と面**: `list_vertices` / `get_vertex` / `set_vertex` / `list_faces`
  (位置・法線・UV・追加 UV・ウェイト・エッジ倍率・SDEF/QDEF)
- **表示枠**: `list_nodes` / `get_node` / `set_node` / `add_node` / `delete_node`
- **剛体**: `list_bodies` / `get_body` / `set_body` / `add_body` / `delete_body`
- **ジョイント**: `list_joints` / `get_joint` / `set_joint` / `add_joint` / `delete_joint`
- **柔体**: `list_soft_bodies` / `get_soft_body` / `set_soft_body` (PMX 2.1 の全係数)
- **ヘッダ**: `get_header` / `set_header`
- **モーフの中身**: `get_morph` / `set_morph` / `set_morph_offsets` / `add_morph` / `delete_morph`
  (頂点・UV・ボーン・材質・グループ・インパルスの各オフセット)
- **材質**: `get_material` / `delete_material`
- **ボーン**: `set_bone_ik` / `add_bone` / `delete_bone`

拡張:

- `set_bone` が全項目に対応 — 親・接続先・変形階層・付与・**軸固定**・**ローカル軸**・
  外部親・物理後変形。ローカル軸は PEPlugin のインターフェイスに出ていないため、
  実体側のフィールドを読み書きします。X と Z を渡すと仕様どおり Y = Z×X、
  Z' = X×Y を求めて 3 軸まとめて書きます。
- `set_material` が影の各フラグ・スフィア・トゥーン・頂点色・描画種別に対応。
- `get_bone` がローカル軸 (X/Y/Z) と外部親キーを返すように。

覚え書き (実測):

- PMX エディタは **Root と表情の表示枠を `pmx.Node` に持っていません**。別の口で持っているので、
  一覧とは分けて返しています。
- 表示枠の変更は `PmxUpdateObject.Node` では反映されません。全体更新でのみ通ります。
- 要素を追加した直後に更新の対象へ新しい番号を渡すと範囲外になります (向こうの一覧はまだ増えていない)。
- ヘッダは保存時に中身から書き直されます。

## 0.1.0 - 2026-08-26

初回リリース / Initial release.

- PMX エディタ起動と同時に常駐する MCP サーバー (Streamable HTTP, `2025-06-18`)
- ツール 18 個: モデル情報 / ボーン / 材質 / モーフ / 選択 / カメラ / スクリーンショット / 開く・保存 / Undo・Redo
- ループバック待ち受け + Origin チェック + 任意の Bearer トークン
- `allowWrite` / `allowFileAccess` による読み取り専用モード
- Visual Studio 不要のビルドスクリプト (`build.ps1`) と MSBuild 用 csproj
