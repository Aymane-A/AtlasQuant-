import json, urllib.request, time, hashlib
from pathlib import Path
end=int(time.time()//3600)*3600000
url=f"https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1h&startTime={end-3600000}&endTime={end-1}&limit=1"
with urllib.request.urlopen(url,timeout=30) as r: raw=r.read()
rows=json.loads(raw)
assert len(rows)==1 and rows[0][0]==end-3600000 and rows[0][6]==end-1
p=Path("TEST_RECORD.json")
data=json.dumps({"test_only":True,"binance_sha256":hashlib.sha256(raw).hexdigest(),"closed_hour":rows[0][0]},sort_keys=True).encode()
with p.open("xb") as f: f.write(data)
try:
    with p.open("xb") as f: f.write(data)
except FileExistsError: pass
else: raise AssertionError("duplicate accepted")
assert p.read_bytes()==data
