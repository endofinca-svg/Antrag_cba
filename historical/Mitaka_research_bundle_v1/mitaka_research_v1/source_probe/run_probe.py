from pathlib import Path
import shutil, subprocess,json,re,numpy as np,hashlib
root=Path(__file__).resolve().parent
text=(root/'mitaka_c/precomp.c').read_text()
results=[]
for n in [512,1024]:
 d=root/f'probe_{n}';d.mkdir(exist_ok=True)
 for p in (root/'mitaka_c').glob('*'):shutil.copy2(p,d/p.name)
 (d/'param.h').write_text((d/'param.h').read_text().replace('#define MITAKA_D 1024',f'#define MITAKA_D {n}'))
 shutil.copy2(root/'source_probe.c',d/'source_probe.c')
 cmd=['gcc','-std=c11','-O2','source_probe.c','precomp.c','poly.c','fft.c','fpr.c','-lm','-o','source_probe']
 cp=subprocess.run(cmd,cwd=d,capture_output=True,text=True)
 if cp.returncode:raise RuntimeError(cp.stderr)
 r=json.loads(subprocess.check_output(['./source_probe'],cwd=d,text=True))
 branch=text.split('#elif MITAKA_D == 1024')[0] if n==512 else text.split('#elif MITAKA_D == 1024')[1].split('#endif')[0]
 arr={}
 for name in ['b10','b11','b20','b21','h']:
  s=re.search(r'double precomp_'+name+r'\[MITAKA_D\] = \{([^}]+)\}',branch).group(1)
  arr[name]=np.array([int(x.strip()) for x in s.split(',')],dtype=np.int64)
 def mul(a,b):
  c=np.convolve(a,b);c[:n-1]-=c[n:];return c[:n]
 det=mul(arr['b10'],arr['b21'])-mul(arr['b11'],arr['b20'])
 r['det_constant']=int(det[0]);r['det_other_nonzero']=int(np.count_nonzero(det[1:]))
 r['pk_b1_valid']=bool(np.all((mul(arr['b10'],arr['h'])-arr['b11'])%12289==0))
 r['pk_b2_valid']=bool(np.all((mul(arr['b20'],arr['h'])-arr['b21'])%12289==0))
 S=np.abs(np.fft.fft(arr['b10'],2*n)[1::2])**2+np.abs(np.fft.fft(arr['b11'],2*n)[1::2])**2
 r['quality_alpha']=float(np.sqrt(max(max(S)/12289,12289/min(S))))
 r['S_min']=float(min(S));r['S_max']=float(max(S));results.append(r)
(root/'source_probe_results.json').write_text(json.dumps(results,indent=2)+'\n')
manifest={'repository':'https://github.com/espitau/Mitaka-EC22','commit':'7429ff97fe8054fc2289acbe497104f82c1790ab','access_date':'2026-12-02','note':'Source text normalized CRLF to LF. probe_512 modifies MITAKA_D only. Public fixed benchmark keys are used solely for structure verification.','files':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'mitaka_c').glob('*')}}
(root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps(results,indent=2))
