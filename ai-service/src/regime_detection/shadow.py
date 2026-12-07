import json
import time
import uuid
import pandas as pd
from .config import safe_path
from .reporting import write_json
from .live import fetch_daily, predict


def once(model_path,output,now=None,fetcher=fetch_daily):
    output = safe_path(output)
    model_path = safe_path(model_path)
    now = pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
    log = {'at':str(now),'model_path':str(model_path)}
    try:
        # Only a selected artifact from a completed historical experiment is accepted.
        if (model_path.parent/'INVALID.md').exists():
            raise ValueError('Historical experiment was invalidated')
        summary = json.loads((model_path.parent/'summary.json').read_text())
        if model_path.name != 'selected_model.json' or not summary.get('selected'):
            raise ValueError('Completed historical validation required')
        artifact = json.loads(model_path.read_text())
        expected = json.loads((model_path.parent/summary['selected']/'test/model.json').read_text())
        if artifact != expected or not artifact['model']['converged']:
            raise ValueError('Model differs from validated artifact or failed convergence')
        log['model_version'] = artifact['version']
        result = predict(artifact,fetcher(now),now)
        filename = now.floor('D').strftime('%Y%m%d')+'_'+artifact['version']+'.json'
        try:
            write_json(output/'predictions'/filename,result)
            log['status'] = 'ok'
        except FileExistsError:
            log['status'] = 'already_recorded'
    except Exception as exc:
        log.update(status='error',error=f'{type(exc).__name__}: {exc}')
    write_json(output/'logs'/(uuid.uuid4().hex+'.json'),log)
    return log


def monitor(model_path,output,interval=3600):
    if interval<60:
        raise ValueError('Minimum poll interval is 60 seconds')
    try:
        while True:
            print(json.dumps(once(model_path,output)),flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        return
