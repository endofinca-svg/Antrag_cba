"""三组对照实验（Antrag-512）：B 整数组、C 扩展组、E 联合组。

测试实例与主实验完全一致：antrag_512/data/real_keys.npz 中编号 20–119 的 100 把密钥，
三档非对称噪声 (p01=0.001, p10=0.01/0.05/0.10)，噪声种子 [51214003, key]，
independent 信道、rho=0.5（与 antrag_512/run_structure.py 相同）。
每组只读取自己那一组的观测，真值只在解码结束后用于评价。

    python run_comparison.py --workers 10 --out results/three_group_results.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent
ANTRAG = ROOT.parent / 'antrag_512'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ANTRAG) not in sys.path:
    sys.path.insert(0, str(ANTRAG))

import expanded_baselines as EB  # noqa: E402
import integer_baselines as IB  # noqa: E402
from algebraic_completion import PublicCompletion, select_completion  # noqa: E402
from channel_models import audit_channel, corrupt_key  # noqa: E402
from experiment import LOG_PRIOR, Transform  # noqa: E402
from full_key import FullKey  # noqa: E402
from iterative import recover_iterative  # noqa: E402
from structured_decoder import prefix_channel_score  # noqa: E402

SETTINGS = [(0.001, 0.01), (0.001, 0.05), (0.001, 0.10)]
SEED = 51214003
N = 512
Q = 12289

TRANSFORM = None
BRIDGE = None
DATA = None
LIMIT = None

ALL_METHODS = ['B0_raw', 'B1_marginal_map', 'B2_guess_verify',
               'C0_ifft_round', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec',
               'E_joint']


def initialize():
    global TRANSFORM, BRIDGE, DATA, LIMIT
    LIMIT = threadpool_limits(limits=1)
    TRANSFORM = Transform()
    BRIDGE = FullKey('native')
    DATA = np.load(ANTRAG / 'data' / 'real_keys.npz')
    PublicCompletion.setup()


def _pair_errors(f_est, g_est, truth):
    ef = int(np.count_nonzero(np.asarray(f_est, dtype=np.int8) != truth[0]))
    eg = int(np.count_nonzero(np.asarray(g_est, dtype=np.int8) != truth[1]))
    return ef, eg


def _fft_only_score(f, g, obs_w, p01, p10):
    s = 0.0
    for poly, est in enumerate((f, g)):
        est = np.asarray(est, dtype=np.int8)
        s += prefix_channel_score(TRANSFORM.fft(est), obs_w[poly], p01, p10, 48)
        s += float(LOG_PRIOR[est.astype(int) + 128].sum())
    return s


def _complete_candidate(f_cand, g_cand, h, obs_w, p01, p10):
    """公开关系补全：候选 f（或 g）经 h 补出另一端并通过全部公开检查即接受。"""
    completion = PublicCompletion(h)
    pairs, stats = completion.pairs([f_cand], [g_cand], TRANSFORM)
    out = {'accepted': bool(pairs), 'pairs': len(pairs)}
    if not pairs:
        return out
    best = max(pairs, key=lambda fg: _fft_only_score(fg[0], fg[1], obs_w, p01, p10))
    out['f'], out['g'] = best
    return out


def evaluate(task):
    key, setting, cfg = task
    p01, p10 = SETTINGS[setting]
    truth = DATA['coefficients'][key]
    cache = DATA['caches'][key]
    h = DATA['public_hint'][key]
    obs_i, obs_w = corrupt_key(truth, cache, p01, p10, [SEED, key], model='independent', rho=.5)
    noise = audit_channel(truth, cache, obs_i, obs_w)
    rec = {'key': key, 'setting': setting, 'p01': p01, 'p10': p10,
           'noise': {'flips_01': noise['flips_01'], 'flips_10': noise['flips_10'],
                     'observed_p01': noise['observed_p01'], 'observed_p10': noise['observed_p10'],
                     'fields_f': noise['fields']['f'], 'fields_g': noise['fields']['g'],
                     'fields_b10': noise['fields']['b10'], 'fields_b11': noise['fields']['b11']},
           'methods': {}}
    methods = rec['methods']
    wanted = set(cfg['methods'])

    # ---------------- B 组：仅整数观测 ----------------
    if 'B0_raw' in wanted:
        t0 = time.perf_counter()
        est = IB.raw_readback(obs_i)
        ef, eg = _pair_errors(est['f'], est['g'], truth)
        methods['B0_raw'] = {'fg_exact': ef == 0 and eg == 0, 'errors_f': ef, 'errors_g': eg,
                             'seconds': time.perf_counter() - t0}

    if 'B1_marginal_map' in wanted:
        t0 = time.perf_counter()
        est = IB.marginal_map(obs_i, p01, p10)
        ef, eg = _pair_errors(est['f'], est['g'], truth)
        methods['B1_marginal_map'] = {'fg_exact': ef == 0 and eg == 0, 'errors_f': ef, 'errors_g': eg,
                                      'seconds': time.perf_counter() - t0,
                                      'note': 'per-coefficient posterior mode'}

    if 'B2_guess_verify' in wanted:
        t0 = time.perf_counter()
        km_f = IB.PublicKeyMap(h)
        res_f = IB.guess_and_verify(obs_i[0], km_f, p01, p10, budget=cfg['budget'],
                                    time_budget=cfg.get('guess_time_budget'))
        completion = PublicCompletion(h)
        res_g = None
        if completion.h_inverse is not None:
            km_g = IB.PublicKeyMap(completion.h_inverse)
            res_g = IB.guess_and_verify(obs_i[1], km_g, p01, p10, budget=cfg['budget'],
                                        time_budget=cfg.get('guess_time_budget'))
        sec = time.perf_counter() - t0
        accepted_f = bool(res_f['accepted'])
        accepted_g = bool(res_g and res_g['accepted'])
        b2 = {'accepted_f': accepted_f, 'accepted_g': accepted_g,
              'accepted': accepted_f or accepted_g,
              'enumerated_f': int(res_f['enumerated']),
              'enumerated_g': int(res_g['enumerated']) if res_g else 0,
              'budget_per_direction': cfg['budget'], 'seconds': sec}
        cand = None
        if accepted_f:
            cand = (res_f['candidate'], res_f['other'])
            b2['accepted_direction'] = 'f'
        elif accepted_g:
            cand = (res_g['other'], res_g['candidate'])
            b2['accepted_direction'] = 'g'
        if cand is not None:
            ef, eg = _pair_errors(cand[0], cand[1], truth)
            b2.update({'errors_f': ef, 'errors_g': eg, 'fg_exact': ef == 0 and eg == 0,
                       'accepted_correct': ef == 0 and eg == 0})
        else:
            b2.update({'errors_f': None, 'errors_g': None, 'fg_exact': False,
                       'accepted_correct': False})
        methods['B2_guess_verify'] = b2

    # ---------------- C 组：仅扩展（FFT 浮点）观测 ----------------
    if 'C0_ifft_round' in wanted:
        t0 = time.perf_counter()
        f_est = EB.ifft_round(obs_w[0], TRANSFORM)
        g_est = EB.ifft_round(obs_w[1], TRANSFORM)
        ef, eg = _pair_errors(f_est, g_est, truth)
        methods['C0_ifft_round'] = {'fg_exact': ef == 0 and eg == 0, 'errors_f': ef, 'errors_g': eg,
                                    'seconds': time.perf_counter() - t0}

    if 'C1_bayes_coord' in wanted:
        t0 = time.perf_counter()
        f_est = EB.bayes_coordinate_round(obs_w[0], p01, p10, TRANSFORM)
        g_est = EB.bayes_coordinate_round(obs_w[1], p01, p10, TRANSFORM)
        ef, eg = _pair_errors(f_est, g_est, truth)
        methods['C1_bayes_coord'] = {'fg_exact': ef == 0 and eg == 0, 'errors_f': ef, 'errors_g': eg,
                                     'seconds': time.perf_counter() - t0}

    for name, mode in (('C2_fft_only_ec', 'base'), ('C3_expanded_ec', 'full')):
        if name not in wanted:
            continue
        r = EB.recover_fft_only_ec(obs_w, p01, p10, TRANSFORM, mode=mode)
        ef, eg = _pair_errors(r['f'], r['g'], truth)
        comp = _complete_candidate(r['f'], r['g'], h, obs_w, p01, p10)
        entry = {'fg_exact': ef == 0 and eg == 0, 'errors_f': ef, 'errors_g': eg,
                 'accepted_by_completion': comp['accepted'],
                 'completion_pairs': comp['pairs'], 'seconds': float(r['seconds']),
                 'iterations': r['iterations'], 'mode': mode}
        if comp['accepted']:
            cef, ceg = _pair_errors(comp['f'], comp['g'], truth)
            rebuilt = BRIDGE.reconstruct(comp['f'], comp['g'])
            four_exact = bool(rebuilt is not None and np.array_equal(rebuilt['coefficients'], truth))
            entry.update({'completed_fg_exact': cef == 0 and ceg == 0,
                          'completed_four_exact': four_exact,
                          'completed_errors_f': cef, 'completed_errors_g': ceg})
        else:
            entry.update({'completed_fg_exact': False, 'completed_four_exact': False})
        methods[name] = entry

    # ---------------- E 组：联合方法（论文主表分支：原整数+FFT候选＋公钥补全） ----------------
    if 'E_joint' in wanted:
        t0 = time.perf_counter()
        recs = [recover_iterative(obs_i[p], obs_w[p], p01, p10, TRANSFORM, max_iter=20, top_bits=6)
                for p in range(2)]
        completion = PublicCompletion(h)
        pairs, checks = completion.pairs(recs[0]['candidates'], recs[1]['candidates'], TRANSFORM)
        public, pstats = select_completion(pairs, obs_i, obs_w, p01, p10, TRANSFORM, BRIDGE,
                                           model='independent', full_cache=False)
        sec = time.perf_counter() - t0
        jf = recs[0]['candidate']; jg = recs[1]['candidate']
        jef, jeg = _pair_errors(jf, jg, truth)
        e = {'accepted': public is not None, 'seconds': sec,
             'iterations': [len(recs[0]['history']), len(recs[1]['history'])],
             'joint_errors_f': jef, 'joint_errors_g': jeg,
             'joint_fg_exact': jef == 0 and jeg == 0,
             'completion_pairs': len(pairs)}
        if public is not None:
            coeff = public['coefficients']
            ef, eg = _pair_errors(coeff[0], coeff[1], truth)
            four = bool(np.array_equal(coeff, truth))
            e.update({'errors_f': ef, 'errors_g': eg, 'fg_exact': ef == 0 and eg == 0,
                      'four_exact': four})
        else:
            e.update({'errors_f': None, 'errors_g': None, 'fg_exact': False, 'four_exact': False})
        methods['E_joint'] = e

    return rec


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start-key', type=int, default=20)
    parser.add_argument('--keys', type=int, default=100)
    parser.add_argument('--settings', type=int, nargs='+', default=[0, 1, 2])
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--budget', type=int, default=20000,
                        help='B2 guess-and-verify 每个方向最多枚举的候选数')
    parser.add_argument('--guess-time-budget', type=float, default=None)
    parser.add_argument('--methods', nargs='+', default=ALL_METHODS)
    parser.add_argument('--out', default=str(ROOT / 'results' / 'three_group_results.json'))
    parser.add_argument('--limit', type=int, default=None, help='仅用于快速自检：只跑前 N 个任务')
    parser.add_argument('--fresh', action='store_true', help='忽略已有输出文件，从头运行')
    args = parser.parse_args()
    out_path = Path(args.out); out_path.parent.mkdir(parents=True, exist_ok=True)
    cfg = {'budget': args.budget, 'guess_time_budget': args.guess_time_budget,
           'methods': args.methods}
    tasks = [(key, s, cfg) for s in args.settings
             for key in range(args.start_key, args.start_key + args.keys)]
    if args.limit:
        tasks = tasks[:args.limit]
    metadata = {'protocol': 'antrag-512 main instances: keys 20-119, three asymmetric noise settings, '
                            'seed 51214003, independent channel rho=0.5',
                'n': N, 'q': Q, 'settings': SETTINGS, 'seed': SEED,
                'budget': args.budget, 'methods': args.methods,
                'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in sorted(ROOT.glob('*.py'))},
                'antrag_source_sha256': {name: hashlib.sha256((ANTRAG / name).read_bytes()).hexdigest()
                                         for name in ['experiment.py', 'iterative.py', 'structured_decoder.py',
                                                      'algebraic_completion.py', 'channel_models.py',
                                                      'float_posterior.py', 'full_key.py']},
                'success_definition': 'fg_exact: all 1024 coefficients of f,g exactly equal to truth'}
    records = []
    done_keys = set()
    if out_path.exists() and not args.fresh:
        try:
            old = json.loads(out_path.read_text())
            for r in old.get('records', []):
                if 'methods' in r and r.get('key') is not None and r.get('setting') is not None:
                    records.append(r)
                    done_keys.add((r['key'], r['setting']))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({'resume_failed': repr(exc)}), flush=True)
            records, done_keys = [], set()
    if done_keys:
        metadata['resumed_from'] = str(out_path)
        metadata['resumed_records'] = len(done_keys)
    tasks = [t for t in tasks if (t[0], t[1]) not in done_keys]
    total = len(records) + len(tasks)
    print(json.dumps({'resume': len(done_keys), 'todo': len(tasks), 'total': total}), flush=True)
    started = time.monotonic()
    last_write = 0.0
    with ProcessPoolExecutor(max_workers=args.workers, initializer=initialize) as ex:
        futures = {ex.submit(evaluate, t): t for t in tasks}
        for fut in as_completed(futures):
            key, s, _ = futures[fut]
            try:
                row = fut.result()
            except Exception as exc:  # noqa: BLE001
                row = {'key': key, 'setting': s, 'error': repr(exc)}
            records.append(row)
            if 'methods' in row:
                print(json.dumps({'done': len(records), 'of': total, 'key': row['key'],
                                  'setting': row['setting'],
                                  'ok': {k: bool(v.get('fg_exact') or v.get('completed_fg_exact'))
                                         for k, v in row['methods'].items()},
                                  'sec': round(row['methods'].get('E_joint', {}).get('seconds', -1), 1)}),
                      flush=True)
            else:
                print(json.dumps({'done': len(records), 'of': total, 'key': key,
                                  'setting': s, 'error': row['error']}), flush=True)
            now = time.monotonic()
            if now - last_write > 30 or len(records) == total:
                payload = {**metadata, 'completed': len(records), 'expected': total,
                           'seconds_elapsed': now - started,
                           'records': sorted(records, key=lambda r: (r.get('setting', -1), r.get('key', -1)))}
                tmp = out_path.with_suffix('.tmp')
                tmp.write_text(json.dumps(payload))
                tmp.replace(out_path)
                last_write = now
    print(json.dumps({'finished': len(records), 'seconds': round(time.monotonic() - started, 1)}), flush=True)


if __name__ == '__main__':
    main()

