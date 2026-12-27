"""独立进程加载 OCR，避免使用主进程的 NumPy、Pillow 二进制依赖。"""
import sys
import json
import os
from pathlib import Path
from contextlib import redirect_stdout

if __name__=="__main__":
    deps = Path(os.environ.get("LOCALAPPDATA","."))/"AUTO-COMIKET"/"rapidocr-3.10.1-py312"
    if deps.is_dir():
        sys.path.insert(0,str(deps))
    entries=json.load(sys.stdin)
    lines={}
    with redirect_stdout(sys.stderr):
        from rapidocr import RapidOCR
        engine=RapidOCR(params={"Global.text_score":0.26,"Global.log_level":"error","Det.limit_type":"max",
            "Det.limit_side_len":1440,"Global.max_side_len":1440,"Det.box_thresh":0.37,
            "EngineConfig.onnxruntime.intra_op_num_threads":6,"EngineConfig.onnxruntime.inter_op_num_threads":1})
        for key,path in entries.items():
            lines[key]=list(engine(path).txts or ())
    print(json.dumps(lines,ensure_ascii=False))
