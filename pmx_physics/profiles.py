"""Registry of implemented physical part types."""
from importlib import import_module

PROFILES={
    "skirt": ("裙摆", "有裙骨的长裙、短裙与开襟衣摆", "pmx_physics.backends.skirt"),
    "long_hair": ("长发", "长后发、单马尾、双马尾等由根到梢的发束", "pmx_physics.backends.long_hair"),
}


def profile(name):
    if name not in PROFILES:
        raise ValueError("未实现的部件类型。用 types 查看已支持的类型。")
    return import_module(PROFILES[name][2])


def configure_parser(name, parser):
    import_module(PROFILES[name][2]+".arguments").configure(parser)
