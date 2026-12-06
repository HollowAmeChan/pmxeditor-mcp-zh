"""Long hair uses the shared group, chain, motion and gravity arguments."""
from pathlib import Path


def configure(start):
    start.set_defaults(closed=False)
    start.add_argument("--strands", choices=["depth", "traditional", "continuous", "authored", "sparse", "independent", "linked"], default=None,
                       help="traditional 沿原骨比较关节硬度、刚体阻尼和质量。默认 depth 沿全链渐宽保护。")
    start.add_argument("--max-angle", type=float, help="整链保护的局部摆角标尺（度，默认 10），同一批各格共用。")
    start.add_argument("--guard-depths", type=float, nargs="+", metavar="DEPTH",
                       help="仅用于上部保护对照。每行给一个截止深度，0 保留局部限位。")
    start.add_argument("--tip-slacks", type=float, nargs="+", metavar="RATIO",
                       help="整链保护首轮各列在最深端的单轴位置余量，单位为本束可摆弧长。")
    start.add_argument("--return-rate", type=float, help="按深度回正的角频率（rad/s，默认 5）。设为 0 时关闭回正。")
    start.add_argument("--radius-ratio", type=float, help="depth 模式的胶囊半径 / 段总长，默认 0.16")
    start.add_argument("--angle-curve", type=Path, help='角限曲线 JSON，节点为 [深度, 最大角倍率] 或 [深度, "free"]')
    start.add_argument("--return-curve", type=Path, help="位置回正曲线 JSON，节点为 [深度, 刚度倍率]")
    start.add_argument("--segments", type=int, help="显式减少主发物理段数的上限。depth 默认沿用每束原有段数，sparse 默认 5。")
    start.add_argument("--card-segments", type=int, help="显式减少碎发物理段数的上限。depth 默认沿用每束原有段数，sparse 默认 3。")
    start.add_argument("--depth-pins", type=int, nargs="+", metavar="BONE",
                       help="可选，用原骨索引指定全组选区的固定挂点，用于根梢深度计算")
    start.add_argument("--lift-support", action="store_true",
                       help="为独立主束加垂向支撑以减轻普通重力下的下坠")
