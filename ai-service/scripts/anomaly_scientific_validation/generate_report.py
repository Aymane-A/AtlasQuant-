import json,sys
with open(sys.argv[1],encoding='utf8') as f: d=json.load(f)
print('# Pilot scientific evaluation — not a gate decision')
print(f"Evaluable: {d['common_evaluable']}/{d['hours']}")
for name,m in d['metrics'].items(): print(name,m)
print('Paired F1 difference intervals:',d['paired_f1_difference_ci'])
