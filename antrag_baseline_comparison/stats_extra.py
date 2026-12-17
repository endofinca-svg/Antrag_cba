"""基于已有 300 条 JSON 记录的补充统计（不重跑任何恢复实验）。

输出:
  stage_contribution.csv     补全前/补全新增/最终正确 的阶段贡献（C2/C3/E，三档及合计）
  paired_tests.csv           C3 vs E 的配对 McNemar 精确检验（补全前、补全后）
  cross_setting_summary.csv  按密钥跨三档比较 E 与 C3（补全后、补全前）+ 分组 bootstrap 95% 区间
  timing_paired.csv          同实例配对耗时比较（描述性；注意两者计时范围不同，见 README）
  sensitivity_excl66.csv     剔除 key 66 后各方法三档最终整对率（n=99）
  extra_stats.json           以上全部数值的机器可读汇总
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
ORDER = ['B0_raw', 'B1_marginal_map', 'B2_guess_verify', 'C0_ifft_round',
         'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec', 'E_joint']
HAS_ACCEPT = {'B2_guess_verify', 'C2_fft_only_ec', 'C3_expanded_ec', 'E_joint'}


def flags(name, m):
    """返回 (pre, accepted, final, four)。未定义的字段为 None。"""
    if name in ('B0_raw', 'B1_marginal_map', 'C0_ifft_round', 'C1_bayes_coord'):
        ok = bool(m['fg_exact'])
        return ok, None, ok, None
    if name == 'B2_guess_verify':
        acc = bool(m['accepted']); fin = bool(m.get('accepted_correct', False))
        return fin, acc, fin, None
    if name in ('C2_fft_only_ec', 'C3_expanded_ec'):
        acc = bool(m.get('accepted_by_completion', False))
        fin = bool(m.get('completed_fg_exact', False))
        return bool(m['fg_exact']), acc, fin, (bool(m.get('completed_four_exact', False)) if acc else None)
    if name == 'E_joint':
        acc = bool(m['accepted']); fin = bool(m['fg_exact'])
        return bool(m['joint_fg_exact']), acc, fin, (bool(m['four_exact']) if acc else None)
    raise KeyError(name)


def mcnemar_exact(b, c):
    """双侧精确 McNemar 检验：b、c 为两种不一致方向的对数。"""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(0, min(b, c) + 1)) * (0.5 ** n)
    return min(1.0, 2.0 * tail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', default=str(ROOT / 'results' / 'three_group_results.json'))
    ap.add_argument('--outdir', default=str(ROOT))
    ap.add_argument('--bootstrap', type=int, default=20000)
    ap.add_argument('--seed', type=int, default=20261217)
    args = ap.parse_args()
    data = json.load(open(args.input))
    recs = [r for r in data['records'] if 'methods' in r]
    keys = sorted({r['key'] for r in recs})
    settings = sorted({r['setting'] for r in recs})
    out = Path(args.outdir); out.mkdir(parents=True, exist_ok=True)
    F = {(r['key'], r['setting'], name): flags(name, r['methods'][name])
         for r in recs for name in ORDER if name in r['methods']}
    idx = {(r['key'], r['setting']): r for r in recs}
    stats = {}

    # ---------- T6 阶段贡献 ----------
    stage_rows = []
    tot = {name: {'pre': 0, 'added': 0, 'final': 0, 'false_accept': 0, 'no_output': 0, 'n': 0}
           for name in ('C2_fft_only_ec', 'C3_expanded_ec', 'E_joint')}
    for name in ('C2_fft_only_ec', 'C3_expanded_ec', 'E_joint'):
        for s in settings:
            pre = fin = acc = False; fa = no = 0; n = 0
            for k in keys:
                pre, a, fin, _ = F[(k, s, name)]
                n += 1
                tot[name]['n'] += 1
                tot[name]['pre'] += int(pre)
                tot[name]['final'] += int(fin)
                tot[name]['added'] += int(fin and not pre)
                tot[name]['false_accept'] += int(a and not fin)
                tot[name]['no_output'] += int(a is False)
            pre_n = sum(int(F[(k, s, name)][0]) for k in keys)
            fin_n = sum(int(F[(k, s, name)][2]) for k in keys)
            added_n = sum(int(F[(k, s, name)][2] and not F[(k, s, name)][0]) for k in keys)
            lost_n = sum(int(F[(k, s, name)][0] and not F[(k, s, name)][2]) for k in keys)
            fa_n = sum(int((F[(k, s, name)][1] is True) and not F[(k, s, name)][2]) for k in keys)
            stage_rows.append({'method': name, 'setting': s, 'p10': idx[(keys[0], s)]['p10'], 'n': n,
                               'pre_fg_exact': pre_n, 'added_by_completion': added_n,
                               'final_fg_exact': fin_n, 'lost_after_completion': lost_n,
                               'false_accept': fa_n,
                               'share_final_from_completion': round(added_n / fin_n, 4) if fin_n else ''})
    for name, t in tot.items():
        stage_rows.append({'method': name, 'setting': 'all', 'p10': '', 'n': t['n'],
                           'pre_fg_exact': t['pre'], 'added_by_completion': t['added'],
                           'final_fg_exact': t['final'], 'lost_after_completion': t['pre'] - (t['final'] - t['added']),
                           'false_accept': t['false_accept'],
                           'share_final_from_completion': round(t['added'] / t['final'], 4) if t['final'] else ''})
    with open(out / 'stage_contribution.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(stage_rows[0].keys())); w.writeheader(); w.writerows(stage_rows)
    stats['stage_contribution'] = stage_rows

    # ---------- T5 配对 McNemar（C3 vs E） ----------
    paired_rows = []
    for phase, pos in (('pre', 0), ('final', 2)):
        for s in settings:
            b = c = 0
            for k in keys:
                a_ok = F[(k, s, 'C3_expanded_ec')][pos]; e_ok = F[(k, s, 'E_joint')][pos]
                b += int(a_ok and not e_ok)
                c += int(e_ok and not a_ok)
            p = mcnemar_exact(b, c)
            paired_rows.append({'phase': phase, 'setting': s, 'p10': idx[(keys[0], s)]['p10'], 'n': len(keys),
                                'c3_only': b, 'e_only': c, 'both': sum(
                                    int(F[(k, s, 'C3_expanded_ec')][pos] and F[(k, s, 'E_joint')][pos]) for k in keys),
                                'neither': sum(
                                    int((not F[(k, s, 'C3_expanded_ec')][pos]) and (not F[(k, s, 'E_joint')][pos])) for k in keys),
                                'mcnemar_exact_p_two_sided': p})
    with open(out / 'paired_tests.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(paired_rows[0].keys())); w.writeheader(); w.writerows(paired_rows)
    stats['paired_tests'] = paired_rows

    # ---------- T5 跨档（按密钥）与分组 bootstrap ----------
    rng = np.random.default_rng(args.seed)
    cross_rows = []
    for phase, pos in (('final', 2), ('pre', 0)):
        per_key_gain = np.array([np.mean([F[(k, s, 'E_joint')][pos] - F[(k, s, 'C3_expanded_ec')][pos]
                                          for s in settings]) for k in keys])

        wins = np.array([sum(1 for s in settings if F[(k, s, 'E_joint')][pos] and not F[(k, s, 'C3_expanded_ec')][pos])
                         for k in keys])
        dist = {w: int(np.sum(wins == w)) for w in range(len(settings) + 1)}
        mean_gain = float(per_key_gain.mean())
        boots = rng.choice(per_key_gain, size=(args.bootstrap, len(keys)), replace=True).mean(axis=1)
        lo, hi = np.percentile(boots, [2.5, 97.5])
        cross_rows.append({'phase': phase, 'n_keys': len(keys), 'n_settings': len(settings),
                           'keys_with_gain_0': dist.get(0, 0), 'keys_with_gain_1': dist.get(1, 0),
                           'keys_with_gain_2': dist.get(2, 0), 'keys_with_gain_3': dist.get(3, 0),
                           'total_extra_successes': int(wins.sum()), 'total_cases': len(keys) * len(settings),
                           'equal_weight_mean_gain': round(mean_gain, 4),
                           'bootstrap_ci95_low': round(float(lo), 4), 'bootstrap_ci95_high': round(float(hi), 4),
                           'bootstrap_reps': args.bootstrap, 'bootstrap_seed': args.seed})
    with open(out / 'cross_setting_summary.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(cross_rows[0].keys())); w.writeheader(); w.writerows(cross_rows)
    stats['cross_setting'] = cross_rows

    # ---------- 配对耗时（描述性） ----------
    timing_rows = []
    for s in settings:
        tc = np.array([idx[(k, s)]['methods']['C3_expanded_ec']['seconds'] for k in keys])
        te = np.array([idx[(k, s)]['methods']['E_joint']['seconds'] for k in keys])
        d = tc - te
        timing_rows.append({'setting': s, 'p10': idx[(keys[0], s)]['p10'], 'n': len(keys),
                            'median_c3': round(float(np.median(tc)), 2), 'median_e': round(float(np.median(te)), 2),
                            'median_ratio_c3_over_e': round(float(np.median(tc) / np.median(te)), 3),
                            'median_reduction_pct': round(100 * (1 - float(np.median(te) / np.median(tc))), 2),
                            'cases_e_faster': int(np.sum(te < tc)),
                            'median_paired_diff_c3_minus_e': round(float(np.median(d)), 2),
                            'mean_paired_diff_c3_minus_e': round(float(np.mean(d)), 2)})
    with open(out / 'timing_paired.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(timing_rows[0].keys())); w.writeheader(); w.writerows(timing_rows)
    stats['timing_paired'] = timing_rows

    # ---------- T3 敏感性：剔除 key 66 ----------
    sens_rows = []
    for name in ORDER:
        for s in settings:
            ks = [k for k in keys if k != 66]
            fin = sum(int(F[(k, s, name)][2]) for k in ks)
            sens_rows.append({'method': name, 'setting': s, 'p10': idx[(keys[0], s)]['p10'], 'n': len(ks),
                              'final_fg_exact': fin, 'final_rate': round(fin / len(ks), 4)})
    # 66 号密钥本身的 B2 记录
    k66 = [{'setting': s, 'enumerated_f': idx[(66, s)]['methods']['B2_guess_verify']['enumerated_f'],
            'enumerated_g': idx[(66, s)]['methods']['B2_guess_verify']['enumerated_g'],
            'accepted': idx[(66, s)]['methods']['B2_guess_verify']['accepted']} for s in settings]
    with open(out / 'sensitivity_excl66.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(sens_rows[0].keys())); w.writeheader(); w.writerows(sens_rows)
    # B2 枚举统计
    enum = [idx[(k, s)]['methods']['B2_guess_verify'] for k in keys for s in settings]
    b2 = {'n_cases': len(enum),
          'both_dirs_at_budget': int(sum(1 for m in enum if m['enumerated_f'] >= 20000 and m['enumerated_g'] >= 20000)),
          'one_dir_at_budget': int(sum(1 for m in enum if min(m['enumerated_f'], m['enumerated_g']) <= 0)),
          'mean_total_enumerated': float(np.mean([m['enumerated_f'] + m['enumerated_g'] for m in enum])),
          'sum_total_enumerated': int(sum(m['enumerated_f'] + m['enumerated_g'] for m in enum)),
          'accepted_any': int(sum(1 for m in enum if m['accepted'])),
          'key66': k66}
    stats['b2_enumeration'] = b2
    stats['sensitivity_excl66'] = sens_rows
    (out / 'extra_stats.json').write_text(json.dumps(stats, ensure_ascii=False, indent=1))

    print('== stage ==')
    for r in stage_rows: print(r)
    print('== paired ==')
    for r in paired_rows: print(r)
    print('== cross ==')
    for r in cross_rows: print(r)
    print('== timing ==')
    for r in timing_rows: print(r)
    print('== b2 ==', b2)
    print('== sens (final) ==')
    for r in sens_rows: print(r)


if __name__ == '__main__':
    main()
