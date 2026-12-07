import json
from .config import safe_path


def write_json(path, value):
    path = safe_path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:
        json.dump(value,f,indent=2,allow_nan=False)


def write_csv(path, frame):
    path = safe_path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8',newline='') as f:
        frame.to_csv(f,index=True)
