from pathlib import Path
import json
import os
import subprocess
import numpy as np

ROOT=Path(__file__).resolve().parent

class SageCompletion:
    def __init__(self):
        command=[str(ROOT/'runtime/bin/micromamba'),'run','-p',str(ROOT/'runtime/sage'),
                 'python','-u',str(ROOT/'serve_completion.py')]
        env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
        self.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE,text=True,bufsize=1,env=env)
        ready=self.process.stdout.readline()
        if not ready:raise RuntimeError(self.process.stderr.read())
        if not json.loads(ready).get('ready'):raise RuntimeError(ready)
        self.calls=[]
    def solve(self,f,g):
        request={'f':np.asarray(f,dtype=int).tolist(),'g':np.asarray(g,dtype=int).tolist()}
        self.process.stdin.write(json.dumps(request)+'\n');self.process.stdin.flush()
        line=self.process.stdout.readline()
        if not line:raise RuntimeError(self.process.stderr.read())
        result=json.loads(line)
        self.calls.append({k:v for k,v in result.items() if k not in ['coefficients','public_h']})
        if not result['ok']:return None
        return np.array(result['coefficients'],dtype=np.int64),np.array(result['public_h'],dtype=np.uint16)
    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            self.process.wait(timeout=30)
