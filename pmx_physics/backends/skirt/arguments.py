"""Skirt-specific command options; part discovery needs no simulation dependencies."""


def configure(start):
    topology=start.add_mutually_exclusive_group()
    topology.add_argument("--closed",action="store_true",dest="closed")
    topology.add_argument("--open",action="store_false",dest="closed")
    start.set_defaults(closed=None)
    start.add_argument("--legs",choices=["none","generate","existing"],default="none")
    start.add_argument("--leg-body",type=int,action="append",help="复用的腿刚体索引，可重复")
    start.add_argument("--left-leg",help="左大腿骨名或索引")
    start.add_argument("--right-leg",help="右大腿骨名或索引")
    start.add_argument("--follow",type=float,default=0,help="根部继承大腿旋转比例 0–1")
    start.add_argument("--horizontal",choices=["full","knee_dense"],default="full")
