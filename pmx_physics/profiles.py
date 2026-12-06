"""Registry of implemented physical part types."""
from importlib import import_module

PROFILES={
    "skirt": ("裙摆", "有裙骨的长裙、短裙与开襟衣摆", "pmx_physics.backends.skirt"),
    "long_hair": ("长发", "长后发、单马尾、双马尾等由根到梢的发束", "pmx_physics.backends.long_hair"),
}


def profile(name, layout=None):
    if name not in PROFILES:
        raise ValueError("未实现的部件类型。用 types 查看已支持的类型。")
    if name == "long_hair" and layout == "independent":
        return import_module(PROFILES[name][2]+".independent_profile")
    if name == "long_hair" and layout == "sparse":
        return import_module(PROFILES[name][2]+".sparse_profile")
    if name == "long_hair" and layout == "card_balance":
        return import_module(PROFILES[name][2]+".balance_profile")
    if name == "long_hair" and layout == "depth":
        return import_module(PROFILES[name][2]+".depth_profile")
    if name == "long_hair" and layout == "authored":
        return import_module(PROFILES[name][2]+".authored_profile")
    if name == "long_hair" and layout == "continuous":
        return import_module(PROFILES[name][2]+".continuous_profile")
    if name == "long_hair" and layout == "traditional":
        return import_module(PROFILES[name][2]+".traditional_profile")
    return import_module(PROFILES[name][2])


def configure_parser(name, parser):
    import_module(PROFILES[name][2]+".arguments").configure(parser)
