"""Audit-only regression checks; no real inference and no production-state writes."""
import importlib.util
import json
from pathlib import Path, PurePosixPath
import pytest

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('regime_actions_audit',ROOT/'scripts/audit_regime_actions.py')
audit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
OUTPUT=ROOT/'ai-service/regime_detection_artifacts'
MODEL=(OUTPUT/'historical_v2/selected_model.json').read_bytes()
PROTOCOL=(OUTPUT/'prospective_30d/config/protocol.json').read_bytes()
FEATURES=(ROOT/'ai-service/src/regime_detection/features.py').read_bytes()


def test_frozen_expected_hashes():
    assert audit.frozen_checks(MODEL,PROTOCOL,FEATURES)['all_expected_hashes_match']


@pytest.mark.parametrize('which',['model','protocol','features'])
def test_hash_mismatch_fails_closed(which):
    values=[MODEL,PROTOCOL,FEATURES]
    if which=='model': values[0]+=b' '
    elif which=='protocol':
        p=json.loads(PROTOCOL); p['deadline_minutes_utc']=121
        values[1]=json.dumps(p).encode()
    else: values[2]+=b'\n'
    with pytest.raises(ValueError,match='SHA-256 mismatch'): audit.frozen_checks(*values)


def test_windows_manifest_is_not_a_posix_manifest():
    p=json.loads(PROTOCOL)
    failures=audit.posix_source_mismatches(p,ROOT/'ai-service/src/regime_detection')
    assert len(failures)==7
    assert PurePosixPath('prospective\\protocol.py').parts==('prospective\\protocol.py',)
    assert PurePosixPath('prospective/protocol.py').parts==('prospective','protocol.py')


@pytest.mark.parametrize('minute,eligible',[(9.999,False),(10,True),(115,True),(120,True),(120.00001,False)])
def test_frozen_retry_boundary_expression(minute,eligible):
    p=json.loads(PROTOCOL)
    assert (p['slot_minutes_utc']<=minute<=p['deadline_minutes_utc']) is eligible


def test_raw_protocol_hash_is_distinct_from_content_hash():
    result=audit.frozen_checks(MODEL,PROTOCOL,FEATURES)
    assert result['protocol_file_sha256']!=result['protocol_canonical_sha256']
