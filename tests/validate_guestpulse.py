"""Offline structural checks; not an n8n integration test."""
import json, pathlib, subprocess, re
root = pathlib.Path(__file__).resolve().parents[1]
fixtures = sorted((root/'fixtures').glob('*.json'))
assert len(fixtures) == 22
for f in fixtures: json.loads(f.read_text())
print('PASS: 22 fixture JSON files parse')
for f in sorted((root/'workflows').glob('*.json')):
    d = json.loads(f.read_text()); assert d['active'] is False
    assert d['settings']['saveDataErrorExecution'] == 'none'
    assert d['settings']['saveDataSuccessExecution'] == 'none'
    assert d['settings']['saveManualExecutions'] is False
    assert d['settings']['saveExecutionProgress'] is False
    names = {n['name'] for n in d['nodes']}; assert len(names)==len(d['nodes'])
    for source, outputs in d['connections'].items():
        assert source in names
        for branches in outputs.values():
            for branch in branches:
                for target in branch: assert target['node'] in names
    for n in d['nodes']:
        for c in n.get('credentials',{}).values(): assert c['id'].startswith('REPLACE_WITH_')
        code = n['parameters'].get('jsCode')
        if code: subprocess.run(['node','--check'],input='async function check(){\n'+code+'\n}',text=True,check=True)
    print(f'PASS: {f.name}: inactive, connections, credential placeholders, JavaScript syntax')
assert 'PRIMARY KEY' in (root/'sql/schema_guestpulse.sql').read_text()
subprocess.run(['bash','-n',str(root/'scripts/local_test_curl.sh')],check=True)
print('PASS: SQL primary key present; shell syntax valid')
