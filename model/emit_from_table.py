#!/usr/bin/env python3
"""re-emit PATTERN.sv / dram.dat from a verified table (no re-planning): emit_from_table.py table_v3.json"""
import sys, os, json
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import plan3
from gen_pattern_sv import emit
t = json.load(open(os.path.join(HERE, sys.argv[1])))
seed = t['cfg'][0]
d, st = plan3.initial_state(seed)
emit(d, t['words'], os.path.join(ROOT, 'Exercise', '00_TESTBED'), os.path.join(HERE, 'PATTERN.tmpl.sv'))
emit(d, t['words'], os.path.join(ROOT, 'sim_env', 'pat_mut'), os.path.join(HERE, 'PATTERN.tmpl.sv'), keep_mut=True)
print("emitted", len(t['words']), "commands")
