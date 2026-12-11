"""Check the authors' original Mitaka main, without the observation harness."""
from pathlib import Path
import json
import subprocess

ROOT = Path(__file__).resolve().parent
results = []
for n in [512, 1024]:
    src = ROOT/'build'/f'mitaka_{n}_source'
    out = ROOT/'build'/f'mitaka_original_main_{n}'
    command = ['cc','-Wall','-Wextra','-march=native','-O2',
               *[str(p) for p in sorted(src.glob('*.c'))], '-lm','-o',str(out)]
    build = subprocess.run(command, capture_output=True, text=True, check=True)
    symbols = subprocess.run(['nm','-S','--defined-only',str(out)],
                             capture_output=True,text=True,check=True).stdout
    names = {'precomp_b10','precomp_b11','precomp_b20','precomp_b21'}
    found = [line for line in symbols.splitlines() if line.split()[-1] in names]
    assert len(found) == 4
    assert all(line.split()[-2] == 'D' and int(line.split()[1],16)==8*n for line in found)
    results.append({'n':n,'original_main_unchanged':True,'probe_linked':False,
                    'build_command':command,'build_stderr':build.stderr,
                    'four_arrays_in_initialized_data_section':True,'symbols':found,
                    'run':False})
(ROOT/'original_executable_results.json').write_text(json.dumps(results,indent=2))
print(json.dumps([{k:v for k,v in r.items() if k not in ['build_stderr','build_command']} for r in results],indent=2))
