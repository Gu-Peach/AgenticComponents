"""兼容原场景准备命令和导入路径。场景采集、双图渲染与订单导出由 stage1.prepare_scene 负责。"""
from stage1.prepare_scene import (DATASET, ROOT, SOURCE, SceneGeometry, collect_scene,
                                  describe_connections, main, prepare, read_json, read_model)


if __name__ == "__main__":
    main()
