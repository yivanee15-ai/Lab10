#!/usr/bin/env python3
import json, os, subprocess, sys, re
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
lst = json.load(open(os.path.join(HERE, 'list.json')))
sel = sys.argv[1] if len(sys.argv) > 1 else ''
lst = [m for m in lst if sel in m['name']]
def run(m):
    env = dict(os.environ, CHK='1')
    if m['pat'] == 'mut': env['PAT'] = os.path.join(ROOT, 'sim_env', 'pat_mut')
    dut = os.path.normpath(os.path.join(HERE, m['dut']))
    cmd = [os.path.join(ROOT, 'sim_env', 'run.sh'), dut] + m['args']
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
        out = p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        out = 'TIMEOUT'
    msg = 'none'
    for line in out.splitlines():
        if line.startswith('Wrong Answer') or re.match(r'Assertion \d+ is violated', line) or line.startswith('Congratulations'):
            msg = line.strip(); break
    if 'TIMEOUT' in out: msg = 'TIMEOUT'
    if msg == 'none' and ('%Error' in out): msg = 'BUILD-ERROR: ' + out.strip().splitlines()[-1][:100]
    ok = (msg == m['expect'])
    return m['name'], m['expect'], msg, ok
# build every distinct (dut, pat) once before running them in parallel (they share a build directory)
seen = {}; warm = []; rest = []
for m in lst:
    k = (m['dut'], m['pat'])
    (rest if k in seen else warm).append(m); seen[k] = 1
with ThreadPoolExecutor(2) as ex:
    res = list(ex.map(run, warm))
with ThreadPoolExecutor(3) as ex:
    res += list(ex.map(run, rest))
order = {m['name']: i for i, m in enumerate(lst)}
res.sort(key=lambda r: order[r[0]])
for n, e, g, ok in res: print(('OK   ' if ok else 'MISS ') + '%-34s expect=%-26s got=%s' % (n, e, g))
print('detected %d / %d' % (sum(1 for r in res if r[3]), len(res)))
