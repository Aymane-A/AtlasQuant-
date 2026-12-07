"""Read-only automation preflight. Never runs inference, initializes state or uploads.

Exit 2 means the frozen experiment is not ready for the requested automation.
This is an audit, not a persistence implementation or a workaround for frozen checks.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys

MODEL_SHA = '8d19780c541fd3f4582d13df3b362946a9290c9924b252f0f5a0f66c1accc719'
PROTOCOL_SHA = 'ccd1cc6a0dc0d41c4accfc6a0255b4678af615ca0b7c133704d4d1744f97960c'
FEATURE_SHA = 'ab85b9e18c646e809c32e1081837c8b366603ca9eebe16b9b605f4991850418f'
VERSION = '129529e9b41acd8a'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def frozen_checks(model_bytes, protocol_bytes, feature_source):
    a=json.loads(model_bytes); p=json.loads(protocol_bytes)
    if hashlib.sha256(model_bytes).hexdigest()!=MODEL_SHA:
        raise ValueError('Model file SHA-256 mismatch')
    canonical=digest({k:v for k,v in p.items() if k!='protocol_hash'})
    if canonical!=PROTOCOL_SHA or p['protocol_hash']!=PROTOCOL_SHA:
        raise ValueError('Protocol canonical SHA-256 mismatch')
    feature=digest({'columns':a['columns'],'config':a['config'],'transform':a['transform'],
                    'features_source_sha256':hashlib.sha256(feature_source).hexdigest()})
    if feature!=FEATURE_SHA or p['feature_configuration_hash']!=FEATURE_SHA:
        raise ValueError('Feature configuration SHA-256 mismatch')
    if a['version']!=VERSION or p['model_version']!=VERSION:
        raise ValueError('Model artifact version mismatch')
    return {'candidate':'core_hmm_5','artifact_version':VERSION,'model_file_sha256':MODEL_SHA,
            'protocol_canonical_sha256':canonical,'protocol_file_sha256':hashlib.sha256(protocol_bytes).hexdigest(),
            'feature_configuration_sha256':feature,'all_expected_hashes_match':True}


def posix_source_mismatches(protocol, source):
    """Compare the frozen verifier's POSIX lookup to a normal repository tree.

    PurePosixPath is intentionally used even on Windows. No path normalization,
    aliases, symlinks or monkeypatches are applied to the experiment.
    """
    actual={p.relative_to(source).as_posix() for p in source.rglob('*.py')}
    return [{'protocol_key':name,'posix_lookup':str(PurePosixPath(name)),
             'posix_components':list(PurePosixPath(name).parts)}
            for name in protocol['source_hashes'] if str(PurePosixPath(name)) not in actual]


def audit(root):
    root=Path(root)
    service=root/'ai-service'; output=service/'regime_detection_artifacts'
    state=output/'prospective_30d'; source=service/'src/regime_detection'
    model=output/'historical_v2/selected_model.json'; protocol=state/'config/protocol.json'
    p=json.loads(protocol.read_bytes())
    checks=frozen_checks(model.read_bytes(),protocol.read_bytes(),(source/'features.py').read_bytes())
    if json.loads((output/'historical_v2/summary.json').read_bytes())['selected']!='core_hmm_5':
        raise ValueError('Historical selected candidate mismatch')
    if model.read_bytes()!=(output/'historical_v2/core_hmm_5/test/model.json').read_bytes():
        raise ValueError('Historical evaluated artifact mismatch')
    baseline=json.loads((state/'config/protection_baseline.json').read_bytes())['sha256']
    differences=[name for name,h in baseline.items() if not (root/name).is_file() or sha(root/name)!=h]
    local_source_differences=[]
    for name,h in p['source_hashes'].items():
        # Portable audit lookup only; this does not change how the frozen verifier runs.
        actual=source.joinpath(*name.replace('\\','/').split('/'))
        if not actual.is_file() or sha(actual)!=h: local_source_differences.append(name)
    state_hashes={f.relative_to(state).as_posix():sha(f) for f in state.rglob('*') if f.is_file()}
    mismatches=posix_source_mismatches(p,source)
    return {'automation_operational':False,'phase':'stopped before workflow implementation',
        'frozen_verification':checks,'protected_files_checked':len(baseline),
        'protected_differences':differences,'frozen_source_differences':local_source_differences,
        'existing_state_sha256':state_hashes,'prospective_prediction_files':len(list((state/'predictions').glob('*.json'))),
        'linux':{'native_test_executed':False,'posix_source_lookup_mismatches':mismatches,
                 'result':'Standard Ubuntu checkout cannot pass the unchanged verifier' if mismatches else 'Requires native execution test'},
        'persistence':{'authoritative_remote_store_configured':False,
            'local_atomic_publication_is_remote_durability':False,
            'interruption_window':'After local prediction publication and before any later remote upload/commit',
            'result':'No-loss recovery on destruction of an ephemeral runner is not established'},
        'schedule':{'proposed_utc_cron':['10-59/5 0 * * *','*/5 1 * * *','0 2 * * *'],
            'frozen_deadline':'02:00:00 UTC',
            'final_slot_limit':'A successful prediction must finish by 02:00:00; an attempt starting at 02:00 cannot finish within the window'},
        'runtime_versions':p['runtime_versions']}


if __name__=='__main__':
    result=audit(Path(__file__).resolve().parents[1])
    print(json.dumps(result,indent=2))
    raise SystemExit(2)
