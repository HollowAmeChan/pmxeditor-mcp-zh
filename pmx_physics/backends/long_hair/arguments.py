"""Long hair uses the shared group, chain, motion and gravity arguments."""


def configure(start):
    start.set_defaults(closed=False)
    start.add_argument("--strands", choices=["independent", "linked"], default=None,
                       help="新会话默认逐束独立，linked 用于比较旧版相邻束连结")
    start.add_argument("--lift-support", action="store_true",
                       help="为独立主束加垂向支撑以减轻普通重力下的下坠")
