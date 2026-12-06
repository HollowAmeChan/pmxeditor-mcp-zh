"""Long hair uses the shared group, chain, motion and gravity arguments."""


def configure(start):
    start.set_defaults(closed=False)
    start.add_argument("--strands", choices=["sparse", "independent", "linked"], default=None,
                       help="默认 sparse 沿原骨选少量物理支点。independent 和 linked 可复用历史装配。")
    start.add_argument("--segments", type=int, help="每根主发束的物理段数上限，默认 5")
    start.add_argument("--card-segments", type=int, help="每根附属细束的物理段数上限，默认 3")
    start.add_argument("--depth-pins", type=int, nargs="+", metavar="BONE",
                       help="可选，用原骨索引指定全组选区的固定挂点，用于根梢深度计算")
    start.add_argument("--lift-support", action="store_true",
                       help="为独立主束加垂向支撑以减轻普通重力下的下坠")
