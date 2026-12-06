# 裙子候选预览

CLI 使用随项目提供的 Windows x64 程序 `dist/skirt-preview.exe`，并从 PATH、`dist/ffmpeg.exe` 或环境变量 `FFMPEG` 寻找带 libx264 的 FFmpeg。可用 `SKIRT_PREVIEW_ENGINE` 指向单独构建的解算器。

每个片段长 3 秒，保留 VMD 的 IK 状态、关键帧和插值曲线。解算前先建立起始姿态，再运行片段之前最多 20 个 VMD 帧以积累物理状态。物理步长 1/60 秒。工具先测量同一动作所有候选的逐帧实际蒙皮和可见腿体范围，再用同一取景和固定倍率以每秒 20 帧输出。第二轮沿用首轮取景，只有新的摆幅越过安全边距时才会统一拉远。青色是候选的实际蒙皮三角面，橙色是参与求解的腿部碰撞体。顶点组的局部姿态由 Saba/Bullet 求解。PE 与 MMD 的物理时序会与这个预览不同。

动作目录可通过 `SKIRT_MOTION_DIR` 指向甜茶动作库。本机预设选用《好きish》第 45 帧、《はくちゅーむ》第 225 帧和《Anyone But You》第 345 帧开始的片段。未找到对应舞步时会使用程序生成的同类驱动，并在动作列表标明来源。也可指定自有模型动作 VMD，将自动选取腿部、足 IK 与骨盆变化较大的时间窗。

`hem_peak_rms` 是裙面静止高度分布中下方 35% 范围内的所有顶点，相对片段首帧的位移 RMS 峰值。计算会扣除参考骨（优先下半身）的平移和转动，单位为 PMX 单位。`last_half_second_speed_rms` 是同组顶点最后半秒的速度 RMS，单位为 PMX 单位/秒；自然舞步在结尾可能仍在运动。

## 从源码构建

Windows 需要 Visual Studio C++ x64 工具及 CMake。以下为测试版本，Saba 使用带有其 `external` 依赖的源码树。

- Saba 提交 `29b8efa8b31c8e746f9a88020fb0ad9dcdcf3332`。
- Bullet 2.89 提交 `830f0a9565b1829a07e21e2f16be2aa9966bd28c`。

```powershell
.\pmx_physics\backends\skirt\native\build.ps1 -Saba C:\src\saba -Bullet C:\src\bullet3
```

Saba、Bullet、GLM 和 spdlog 的授权文本在同目录 `licenses` 中。动作 VMD、外部角色模型和 FFmpeg 由本机提供。
