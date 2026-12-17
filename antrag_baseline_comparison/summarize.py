"""汇总 run_comparison.py 的结果：逐例 CSV、汇总 CSV 与文字表格。"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
ORDER = ['B0_raw', 'B1_marginal_map', 'B2_guess_verify',
         'C0_ifft_round', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec', 'E_joint']
GROUP = {'B0_raw': 'B', 'B1_marginal_map': 'B', 'B2_guess_verify': 'B',
         'C0_ifft_round': 'C', 'C1_bayes_coord': 'C', 'C2_fft_only_ec': 'C',
         'C3_expanded_ec': 'C', 'E_joint': 'E'}
LABEL = {
    'B0_raw': 'B0 整数直接读回',
    'B1_marginal_map': 'B1 整数逐系数后验众数',
    'B2_guess_verify': 'B2 整数猜测-验证(有限预算)',
    'C0_ifft_round': 'C0 扩展逆FFT取整',
    'C1_bayes_coord': 'C1 扩展逐频点后验取整',
    'C2_fft_only_ec': 'C2 仅FFT迭代(基础)',
    'C3_expanded_ec': 'C3 仅扩展迭代(基础+副本+beta)',
    'E_joint': 'E 联合方法(整数+FFT+公钥补全)',
}


def success_of(name, m):
    if name in ('C2_fft_only_ec', 'C3_expanded_ec'):
        return bool(m.get('completed_fg_exact') or m.get('fg_exact'))
    return bool(m.get('fg_exact'))


def errors_of(name, m):
    if name in ('C2_fft_only_ec', 'C3_expanded_ec') and m.get('accepted_by_completion'):
        return m.get('completed_errors_f'), m.get('completed_errors_g')
    return m.get('errors_f'), m.get('errors_g')


def percentile(values, q):
    if not values:
        return float('nan')
    return float(np.percentile(values, q))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', default=str(ROOT / 'results' / 'three_group_results.json'))
    ap.add_argument('--outdir', default=str(ROOT))
    args = ap.parse_args()
    data = json.load(open(args.input))
    records = [r for r in data['records'] if 'methods' in r]
    outdir = Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)

    # 逐例长表
    per_case = outdir / 'per_case.csv'
    fields = ['key', 'setting', 'p01', 'p10', 'group', 'method', 'success', 'raw_fg_exact',
              'errors_f', 'errors_g', 'errors_pair', 'raw_errors_f', 'raw_errors_g',
              'seconds', 'accepted', 'four_exact', 'iterations',
              'enumerated_f', 'enumerated_g']
    with open(per_case, 'w', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in records:
            for name in ORDER:
                m = r['methods'].get(name)
                if m is None:
                    continue
                ef, eg = errors_of(name, m)
                pair = None if ef is None or eg is None else int(ef) + int(eg)
                it = m.get('iterations', '')
                if isinstance(it, list):
                    it = int(sum(it))
                writer.writerow({
                    'key': r['key'], 'setting': r['setting'], 'p01': r['p01'], 'p10': r['p10'],
                    'group': GROUP[name], 'method': name,
                    'success': int(success_of(name, m)),
                    'raw_fg_exact': int(bool(m.get('fg_exact'))),
                    'errors_f': ef, 'errors_g': eg, 'errors_pair': pair,
                    'raw_errors_f': m.get('errors_f'), 'raw_errors_g': m.get('errors_g'),
                    'seconds': round(float(m.get('seconds', float('nan'))), 4),
                    'iterations': it,
                    'accepted': int(bool(m.get('accepted', m.get('accepted_by_completion', False)))),
                    'four_exact': int(bool(m.get('four_exact', m.get('completed_four_exact', False)))),
                    'enumerated_f': m.get('enumerated_f', ''), 'enumerated_g': m.get('enumerated_g', ''),
                })

    settings = sorted(set(r['setting'] for r in records))
    summary_rows = []
    for s in settings:
        sub = [r for r in records if r['setting'] == s]
        for name in ORDER:
            ms = [r['methods'][name] for r in sub if name in r['methods']]
            if not ms:
                continue
            succ = [success_of(name, m) for m in ms]
            errs = [sum(x for x in errors_of(name, m) if x is not None) if all(
                x is not None for x in errors_of(name, m)) else None for m in ms]
            errs_num = [e for e in errs if e is not None]
            secs = [float(m.get('seconds', float('nan'))) for m in ms]
            row = {'setting': s, 'p01': sub[0]['p01'], 'p10': sub[0]['p10'], 'group': GROUP[name],
                   'method': name, 'label': LABEL[name], 'n': len(ms),
                   'success': int(sum(succ)), 'success_rate': round(float(np.mean(succ)), 6),
                   'raw_fg_exact': int(sum(bool(m.get('fg_exact')) for m in ms)),
                   'completed_success': int(sum(bool(m.get('completed_fg_exact')) for m in ms)),
                   'four_exact': int(sum(bool(m.get('four_exact', m.get('completed_four_exact', False))) for m in ms)),
                   'mean_errors_pair': round(float(np.mean(errs_num)), 2) if errs_num else '',
                   'median_errors_pair': round(float(np.median(errs_num)), 2) if errs_num else '',
                   'mean_seconds': round(float(np.nanmean(secs)), 4),
                   'median_seconds': round(float(np.nanmedian(secs)), 4),
                   'p95_seconds': round(percentile([x for x in secs if not np.isnan(x)], 95), 4)}
            summary_rows.append(row)

    summary = outdir / 'summary.csv'
    with open(summary, 'w', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    # 文字表格
    print('| setting | p10 | method | n | success | rate | mean errors(pair) | median s | P95 s |')
    print('|---:|---:|---|---:|---:|---:|---:|---:|---:|')
    for row in summary_rows:
        print(f"| {row['setting']} | {row['p10']:.2f} | {row['label']} | {row['n']} | {row['success']} | "
              f"{row['success_rate']*100:.1f}% | {row['mean_errors_pair']} | {row['median_seconds']:.2f} | {row['p95_seconds']:.2f} |")
    (outdir / 'summary_table.md').write_text('\n'.join(
        ['| setting | p10 | method | n | success | rate | mean errors(pair) | median s | P95 s |',
         '|---:|---:|---|---:|---:|---:|---:|---:|---:|'] +
        [f"| {row['setting']} | {row['p10']:.2f} | {row['label']} | {row['n']} | {row['success']} | "
         f"{row['success_rate']*100:.1f}% | {row['mean_errors_pair']} | {row['median_seconds']:.2f} | {row['p95_seconds']:.2f} |"
         for row in summary_rows]) + '\n')


if __name__ == '__main__':
    main()
