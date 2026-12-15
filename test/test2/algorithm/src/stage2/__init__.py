"""工步几何求解包。只有历史调用显式请求旧入口时，才加载旧版分拣实验。"""


def __getattr__(name):
    if name in {"main", "run", "solve_sorting"}:
        from . import sorting

        return getattr(sorting, name)
    raise AttributeError(name)
