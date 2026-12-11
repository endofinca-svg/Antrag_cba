"""Runtime storage/lifetime audit; calls original upstream C routines.

No key-recovery experiment is performed. Observer copies are used only to
compare bytes, never represented as additional resident secret-key fields.
"""
from pathlib import Path
import ctypes as C
import hashlib
import json
import os
import platform
import shutil
import subprocess
import numpy as np

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / 'build'
BUILD.mkdir(exist_ok=True)
P, SZ, UI, INT = C.c_void_p, C.c_size_t, C.c_uint, C.c_int
COMMANDS = []

def bind(lib, name, args, ret=INT):
    f = getattr(lib, name)
    f.argtypes, f.restype = args, ret
    return f

def run(cmd):
    r = subprocess.run(cmd, check=True, capture_output=True, text=True)
    COMMANDS.append({'command': cmd, 'stderr': r.stderr})
    return r.stdout

def build_falcon():
    src = ROOT / 'vendor/falcon'
    meta = BUILD / 'falcon_meta.c'
    meta.write_text('#include "falcon.h"\n#include "inner.h"\n'
                    'size_t audit_rng_size(void) { return sizeof(shake256_context); }\n'
                    'size_t audit_fpr_size(void) { return sizeof(fpr); }\n')
    names = ['codec', 'common', 'falcon', 'fft', 'fpr', 'keygen', 'rng', 'shake', 'sign', 'vrfy']
    out = BUILD / 'libfalcon_original.so'
    run(['cc', '-O2', '-shared', '-fPIC', '-ffp-contract=off',
         '-DFALCON_FPNATIVE=1', '-DFALCON_FPEMU=0', '-DFALCON_AVX2=0',
         '-DFALCON_FMA=0', '-DFALCON_PREFIX=storage_audit', '-I', str(src),
         str(meta), *[str(src / (a + '.c')) for a in names], '-lm', '-o', str(out)])
    return C.CDLL(str(out))

def digest(a):
    return hashlib.sha256(bytes(a)).hexdigest()

def memory_read_matches(a, size=None):
    size = C.sizeof(a) if size is None else size
    fd = os.open('/proc/self/mem', os.O_RDONLY)
    try:
        return os.pread(fd, size, C.addressof(a)) == C.string_at(C.addressof(a), size)
    finally:
        os.close(fd)

def buf(n):
    return C.create_string_buffer(n)

def falcon_case(lib, logn, trial):
    n = 1 << logn
    b = 6 if logn == 9 else 5
    sk_len, pk_len = 1 + n * (2*b + 8)//8, 1 + 14*n//8
    exp_len = (8*logn + 40)*n + 8
    sk, pk, expanded = buf(sk_len), buf(pk_len), buf(exp_len)
    work, verifywork = buf(78*n + 7), buf(8*n + 1)
    ctx = buf(bind(lib, 'audit_rng_size', [], SZ)())
    init = bind(lib, 'shake256_init_prng_from_seed', [P, P, SZ], None)
    seed = f'public-storage-audit-v2-{n}-{trial}'.encode()
    init(ctx, seed, len(seed))
    keygen = bind(lib, 'falcon_keygen_make', [P, UI, P, SZ, P, SZ, P, SZ])
    assert keygen(ctx, logn, sk, sk_len, pk, pk_len, work, len(work)) == 0
    initial_sk_hash = digest(sk)
    C.memset(work, 0xa5, len(work))
    expand = bind(lib, 'falcon_expand_privkey', [P, SZ, P, SZ, P, SZ])
    assert expand(expanded, exp_len, sk, sk_len, work, len(work)) == 0
    # Independently decode the real encoded key AFTER expansion for comparison.
    expected = (C.c_int8 * (4*n))()
    decode = bind(lib, 'storage_audit_trim_i8_decode', [P, UI, UI, P, SZ], SZ)
    offset = 1
    for k, bits in enumerate([b,b,8]):
        used = decode(C.byref(expected, k*n), logn, bits, C.byref(sk, offset), sk_len-offset)
        assert used == bits*n//8
        offset += used
    finish = bind(lib, 'storage_audit_complete_private', [P, P, P, P, UI, P])
    assert finish(C.byref(expected, 3*n), expected, C.byref(expected, n),
                  C.byref(expected, 2*n), logn, verifywork) == 1
    prefix = bytes(work)[:4*n]
    expansion_ints_match = prefix == bytes(expected)
    assert expansion_ints_match and digest(sk) == initial_sk_hash
    payload_address = (C.addressof(expanded) + 8) & ~7
    assert payload_address % 8 == 0
    offset_payload = payload_address - C.addressof(expanded)
    fft = bind(lib, 'storage_audit_FFT', [P, UI], None)
    negate = bind(lib, 'storage_audit_poly_neg', [P, UI], None)
    fft_exact = []
    for slot, k, negative in [(0,1,False),(1,0,True),(2,3,False),(3,2,True)]:
        a = (C.c_double*n)(*[expected[k*n+i] for i in range(n)])
        fft(a, logn)
        if negative:
            negate(a, logn)
        fft_exact.append(bytes(a) == C.string_at(payload_address+slot*8*n, 8*n))
    assert all(fft_exact)
    original_exp_hash = digest(expanded)
    msg = b'original implementation memory lifetime check'
    sig = buf(2048)
    tree = bind(lib, 'falcon_sign_tree', [P,P,C.POINTER(SZ),INT,P,P,SZ,P,SZ])
    dyn = bind(lib, 'falcon_sign_dyn', [P,P,C.POINTER(SZ),INT,P,SZ,P,SZ,P,SZ])
    verify = bind(lib, 'falcon_verify', [P,SZ,INT,P,SZ,P,SZ,P,SZ])
    slen = SZ(len(sig))
    assert tree(ctx, sig, C.byref(slen), 1, expanded, msg, len(msg), work, len(work)) == 0
    after_tree = bytes(work)[:4*n]
    assert verify(sig, slen.value, 1, pk, pk_len, msg, len(msg), verifywork, len(verifywork)) == 0
    tree_unchanged_bytes = sum(x==y for x,y in zip(prefix,after_tree))
    tree_copies_retained = digest(sk) == initial_sk_hash and digest(expanded) == original_exp_hash
    assert tree_copies_retained and after_tree != prefix
    slen = SZ(len(sig))
    assert dyn(ctx, sig, C.byref(slen), 1, sk, sk_len, msg, len(msg), work, len(work)) == 0
    dyn_ints_match = bytes(work)[:4*n] == bytes(expected)
    assert dyn_ints_match
    assert verify(sig, slen.value, 1, pk, pk_len, msg, len(msg), verifywork, len(verifywork)) == 0
    process_memory_read = memory_read_matches(sk) and memory_read_matches(expanded) and memory_read_matches(work, 4*n)
    # A negative control: tree signing needs no surviving encoded/input copy.
    C.memset(sk, 0, len(sk))
    C.memset(work, 0, len(work))
    slen = SZ(len(sig))
    assert tree(ctx, sig, C.byref(slen), 1, expanded, msg, len(msg), work, len(work)) == 0
    assert verify(sig, slen.value, 1, pk, pk_len, msg, len(msg), verifywork, len(verifywork)) == 0
    return dict(n=n, trial=trial, encoded_key_sha256=initial_sk_hash, fg_bits=b,
                encoded_key_bytes=sk_len, f_bytes=n*b//8, g_offset=1+n*b//8,
                F_offset=1+2*n*b//8, expanded_bytes=exp_len,
                expanded_payload_offset=offset_payload,
                expansion_int8_fgFG_exact=expansion_ints_match,
                four_stored_fft_blocks_match_exactly=fft_exact,
                retained_encoded_key_and_expanded_key_survive_tree_sign=tree_copies_retained,
                reused_tmp_full_integer_copy_survives_tree_sign=(after_tree==prefix),
                reused_tmp_integer_bytes_unchanged_after_tree_sign=tree_unchanged_bytes,
                reused_tmp_integer_bytes_total=4*n,
                dynamic_sign_return_int8_fgFG_exact=dyn_ints_match,
                process_memory_read_matches=process_memory_read,
                tree_sign_works_after_clearing_encoded_key_and_work=True)

def build_mitaka(n):
    src = BUILD / f'mitaka_{n}_source'
    shutil.copytree(ROOT/'vendor/mitaka/mitaka_c', src, dirs_exist_ok=True)
    ph = src/'param.h'
    ph.write_text(ph.read_text().replace('#define MITAKA_D 1024', f'#define MITAKA_D {n}'))
    meta = BUILD/f'mitaka_meta_{n}.c'
    meta.write_text('#include <stddef.h>\n#include "poly.h"\n'
                    'size_t audit_sk_size(void){return sizeof(secret_key);}\n'
                    'size_t audit_sig_size(void){return sizeof(signature);}\n')
    names = ['fft','fpr','fips202','normaldist','poly','precomp','randombytes','rng','samplerZ','sign']
    out = BUILD/f'libmitaka_original_{n}.so'
    run(['cc','-O2','-shared','-fPIC','-ffp-contract=off','-I',str(src),str(meta),
         *[str(src/(a+'.c')) for a in names],'-lm','-o',str(out)])
    symbols = run(['nm','-S','--defined-only',str(out)])
    symbol_lines = [l for l in symbols.splitlines() if ' precomp_b' in l]
    return C.CDLL(str(out)), symbol_lines

def negacyclic(a,b):
    n = len(a)
    z = np.convolve(a.astype(np.int64),b.astype(np.int64))
    z[:n-1] -= z[n:]
    return z[:n]

def mitaka_case(n):
    lib, symbol_lines = build_mitaka(n)
    globals_ = [(C.c_double*n).in_dll(lib, f'precomp_b{x}') for x in ['10','11','20','21']]
    before_hashes = [digest(a) for a in globals_]
    coeff = [np.ctypeslib.as_array(a) for a in globals_]
    assert all(np.all(a==np.rint(a)) for a in coeff)
    h = np.ctypeslib.as_array((C.c_double*n).in_dll(lib,'precomp_h'))
    h_times_b10_equals_b11 = bool(np.all((negacyclic(h,coeff[0])-coeff[1])%12289 == 0))
    h_times_b11_equals_b10 = bool(np.all((negacyclic(h,coeff[1])-coeff[0])%12289 == 0))
    determinant = negacyclic(coeff[0],coeff[3])-negacyclic(coeff[1],coeff[2])
    sk = buf(bind(lib,'audit_sk_size',[],SZ)())
    bind(lib,'precomp',[P],None)(sk)
    expansion_preserves_globals = before_hashes == [digest(a) for a in globals_]
    assert expansion_preserves_globals
    fft = bind(lib,'FFT',[P],None)
    exact = []
    for k,a in enumerate(globals_):
        check = (C.c_double*n)(*a)
        fft(check)
        exact.append(bytes(check)==C.string_at(C.addressof(sk)+k*8*n,8*n))
    assert all(exact)
    initial_sk_hash = digest(sk)
    copies_equal = (C.string_at(C.addressof(sk),16*n) == C.string_at(C.addressof(sk)+32*n,16*n))
    assert copies_equal
    bind(lib,'seed_rng',[],None)()
    signature = buf(bind(lib,'audit_sig_size',[],SZ)())
    sign = bind(lib,'sign',[P,P,P],None)
    public = buf(8*n)
    bind(lib,'load_pk',[P],None)(public)
    verify = bind(lib,'verify',[P,P,P])
    libc = C.CDLL(None)
    libc.fflush.argtypes=[P]
    verified = 0
    for trial in range(3):
        message = bytes([trial])*32
        sign(message,sk,signature)
        saved_stdout = os.dup(1)
        try:
            with open(os.devnull,'w') as sink:
                os.dup2(sink.fileno(),1)
                ok = verify(message,public,signature)
                libc.fflush(None)
        finally:
            os.dup2(saved_stdout,1)
            os.close(saved_stdout)
        assert ok == 1
        verified += ok
    signatures_preserve = before_hashes == [digest(a) for a in globals_]
    assert signatures_preserve and digest(sk)==initial_sk_hash
    return dict(n=n, secret_key_bytes=len(sk), global_basis_bytes=4*n*8,
                global_first_row_bytes=2*n*8, globals_hold_exact_integers=True,
                ELF_global_symbols=symbol_lines, globals_preserved_after_expansion=expansion_preserves_globals,
                four_stored_fft_blocks_match_exactly=exact, first_row_GSO_is_byte_copy=copies_equal,
                signatures_verified=verified, globals_and_expanded_key_preserved_after_three_signatures=signatures_preserve,
                h_times_b10_equals_b11_mod_q=h_times_b10_equals_b11,
                h_times_b11_equals_b10_mod_q=h_times_b11_equals_b10,
                determinant_constant=int(determinant[0]),determinant_nonconstant_zero=bool(np.all(determinant[1:]==0)),
                process_memory_read_matches=all(memory_read_matches(a) for a in globals_) and memory_read_matches(sk),
                key_source='upstream public hard-coded test key; not a deployed secret')

def main():
    manifest = json.loads((ROOT/'vendor/mitaka/UPSTREAM.json').read_text())
    git_checks = []
    for f in manifest['files']:
        data = (ROOT/'vendor/mitaka'/f['path']).read_bytes()
        actual = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        git_checks.append({'path':f['path'],'expected':f['sha'],'actual':actual,'exact':actual==f['sha']})
    assert all(a['exact'] for a in git_checks)
    lib = build_falcon()
    assert bind(lib,'audit_fpr_size',[],SZ)() == 8
    result = {'platform':platform.platform(),'compiler':run(['cc','--version']).splitlines()[0],
              'scope':'Linux software byte-residency audit; no physical cold-boot acquisition or decay experiment',
              'mitaka_commit':manifest['commit'], 'mitaka_upstream_blob_checks':git_checks,
              'falcon':[falcon_case(lib,l,t) for l in [9,10] for t in range(3)],
              'mitaka':[mitaka_case(n) for n in [512,1024]],'build_commands':COMMANDS}
    (ROOT/'results.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ['scope','compiler','falcon','mitaka']},indent=2))

if __name__ == '__main__':
    main()
