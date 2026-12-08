"""保留原有工艺点目录脚本的调用方式，实际解析逻辑位于 stage2.catalog_points。"""
from stage2.catalog_points import SYSTEM, geometry_catalog, main, make_experiment, plan_points, resolve


if __name__ == "__main__":
    main()
