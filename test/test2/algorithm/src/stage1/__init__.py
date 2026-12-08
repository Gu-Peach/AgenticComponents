"""阶段一包。对外提供双视图请求构造、订单投影和路线校验，并保留已有的模块导入接口。"""
from .planner import (DATASET, SYSTEM, TASK_FILES, fingerprint, index_records, main, make_request,
                      observed_scene, read_json, strings_in, validate)
from model_client import NoRedirect, read_stream, send_request
