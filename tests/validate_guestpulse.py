"""Offline structural checks; not an n8n integration test."""
import json
import pathlib
import shutil
import subprocess
import sys
root = pathlib.Path(__file__).resolve().parents[1]
fixtures = sorted((root/'fixtures').glob('*.json'))
assert len(fixtures) == 22
for f in fixtures: json.loads(f.read_text(encoding='utf-8'))
print('PASS: 22 fixture JSON files parse')
for f in sorted((root/'workflows').glob('*.json')):
    d = json.loads(f.read_text(encoding='utf-8')); assert d['active'] is False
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
        if code: subprocess.run(['node','--check'],input='async function check(){\n'+code+'\n}',encoding='utf-8',check=True)
    print(f'PASS: {f.name}: inactive, connections, credential placeholders, JavaScript syntax')
assert 'PRIMARY KEY' in (root/'sql/schema_guestpulse.sql').read_text(encoding='utf-8')
print('PASS: SQL primary key present')
bash = 'bash'
if sys.platform == 'win32':
    git = shutil.which('git')
    candidates = [parent/'bin'/'bash.exe' for parent in pathlib.Path(git).resolve().parents] if git else []
    bash = next((str(path) for path in candidates if path.is_file()), None)
    if bash is None:
        raise SystemExit('Install Git for Windows to validate Bash scripts.')
for script in ('scripts/local_test_curl.sh', 'scripts/import_workflows.sh',
               'docker/postgres/init/01-init-dbs.sh'):
    subprocess.run([bash, '-n'], input=(root/script).read_bytes(), check=True)
print('PASS: shell syntax valid')
