# 裙子候选预览

CLI 使用随项目提供的 Windows x64 程序 `dist/skirt-preview.exe`，并从 PATH、`dist/ffmpeg.exe` 或环境变量 `FFMPEG` 寻找带 libx264 的 FFmpeg。可用 `SKIRT_PREVIEW_ENGINE` 指向单独构建的解算器。

每个片段长 3 秒，保留 VMD 的 IK 状态、关键帧和插值曲线。解算前先建立起始姿态，再运行片段之前最多 20 个 VMD 帧以积累物理状态。物理步长 1/60 秒。工具先测量同一动作所有候选的逐帧实际蒙皮和可见腿体范围，再用同一取景和固定倍率以每秒 20 帧输出。第二轮沿用首轮取景，只有新的摆幅越过安全边距时才会统一拉远。青色是候选的实际蒙皮三角面，橙色是参与求解的腿部碰撞体。顶点组的局部姿态由 Saba/Bullet 求解。PE 与 MMD 的物理时序会与这个预览不同。

初筛时，解算器还会每 0.3 秒测量一次整裙和下摆轮廓。下摆使用静止高度最低的 35% 区域。顶点先转换到骨盆参考骨的局部坐标，再投影到固定视角的水平、竖直和两条对角轴。每轴记录最小值、最大值及均值，单位为 PMX 单位。三秒动作得到十组、共 240 个数值，按采样时间组成 `signature`。这一特征只采裙面，比较不同候选时不受角色整体平移、转身和相机缩放干扰。

默认按顶膝、摇摆、旋转、跳跃播放四段内置动作，每段 3 秒、60 张预览帧。顶膝时左膝抵向前摆，右脚支撑。摇摆时双脚踩地，骨盆左右换向。旋转绕竖轴平滑转满一圈，停住以观察余摆。跳跃包含下蹲、双脚腾空、落地缓冲和回稳。动作幅度按角色的腿长缩放。设有足 IK 的模型使用足部目标，只有 FK 腿链的模型使用大腿和膝的旋转。自选 VMD 会自动选取腿部、足 IK 与骨盆变化较大的时间窗。

`hem_peak_rms` 是裙面静止高度分布中下方 35% 范围内的所有顶点，相对片段首帧的位移 RMS 峰值。计算会扣除参考骨（优先下半身）的平移和转动，单位为 PMX 单位。`last_half_second_speed_rms` 是同组顶点最后半秒的速度 RMS，单位为 PMX 单位/秒；自然舞步在结尾可能仍在运动。

## 从源码构建

Windows 需要 Visual Studio C++ x64 工具及 CMake。以下为测试版本，Saba 使用带有其 `external` 依赖的源码树。

- Saba 提交 `29b8efa8b31c8e746f9a88020fb0ad9dcdcf3332`。
- Bullet 2.89 提交 `830f0a9565b1829a07e21e2f16be2aa9966bd28c`。

```powershell
.\pmx_physics\backends\skirt\native\build.ps1 -Saba C:\src\saba -Bullet C:\src\bullet3
.\pmx_physics\backends\skirt\native\build.ps1 -LongHair -Saba C:\src\saba -Bullet C:\src\bullet3
```

Saba、Bullet、GLM 和 spdlog 的授权文本在同目录 `licenses` 中。内置 VMD 由工具生成，自选动作、角色模型和 FFmpeg 由本机提供。

## 长发解算器

少段长发使用 `-SparseHair` 构建 `dist/long-hair-sparse-preview.exe`，也可用 `LONG_HAIR_SPARSE_PREVIEW_ENGINE` 指定。此解算器从临时的 `strand-bones.txt` 读取每束的完整原骨编号，在相同的蒙皮表面测量根、中、梢。

同一构建脚本加 `-LongHair` 会生成独立的 `dist/long-hair-preview.exe`，也可以用 `LONG_HAIR_PREVIEW_ENGINE` 指定程序。两个部件复用上面的 Saba、Bullet、VMD 和渲染时间步长。长发预览用两种颜色区分左右发束，灰色头部标出头骨的运动与朝向。

长发首筛每 0.3 秒记录发根、中段、发梢三个区域的蒙皮重心，转换到头骨局部坐标后比较四个动作。覆盖到骨链末端四分之一、且有至少三个采样顶点的发束进入签名。只有辅助骨链带少量根部权重时，工具另行测量末骨尾端位移。全部发束都缺少可采样的发梢时，使用各链的骨轨迹。

每侧的 `surface_tips`、`bone_tips` 分别记录两类发束数量。`tip_peak_rms` 是该侧可见发束中最大的发梢蒙皮位移 RMS 峰值，`tip_rotation_deg` 记录可见发束末骨相对头骨与首帧的最大转角，`last_half_second_speed_rms` 记录末半秒相对头部的发梢速度 RMS。`bone_tip_peak` 等字段单独记录只有辅助骨端可以测量的发束。

碎发对照用同一脚本的 `-CardBalance` 构建 `dist/long-hair-cards-preview.exe`。该版本读完整的主发和碎发原骨编号，将实际蒙皮碎发着为橙色。
