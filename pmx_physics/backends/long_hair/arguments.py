"""Long hair uses the shared group, chain, motion and gravity arguments."""
from pathlib import Path


def configure(start):
    start.set_defaults(closed=False)
    start.add_argument("--strands", choices=["sparse", "depth", "independent", "linked"], default=None,
                       help="默认 sparse 沿原骨选取物理支点。depth 单独比较深度角限和位置回正。")
    start.add_argument("--max-angle", type=float, help="depth 模式的受控区最大摆角（度，默认 36）")
    start.add_argument("--return-rate", type=float, help="depth 模式的位置回正角频率（rad/s，默认 5）。设为 0 时只比较角限。")
    start.add_argument("--radius-ratio", type=float, help="depth 模式的胶囊半径 / 段总长，默认 0.16")
    start.add_argument("--angle-curve", type=Path, help='角限曲线 JSON，节点为 [深度, 最大角倍率] 或 [深度, "free"]')
    start.add_argument("--return-curve", type=Path, help="位置回正曲线 JSON，节点为 [深度, 刚度倍率]")
    start.add_argument("--segments", type=int, help="每根主发束的物理段数上限。sparse 默认 5，depth 默认 12。")
    start.add_argument("--card-segments", type=int, help="每根附属细束的物理段数上限。sparse 默认 3，depth 默认与主束相同。")
    start.add_argument("--depth-pins", type=int, nargs="+", metavar="BONE",
                       help="可选，用原骨索引指定全组选区的固定挂点，用于根梢深度计算")
    start.add_argument("--lift-support", action="store_true",
                       help="为独立主束加垂向支撑以减轻普通重力下的下坠")
