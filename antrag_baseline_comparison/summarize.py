"""统一口径汇总 run_comparison.py 的结果（v2 修订）。

评价指标（per_case.csv 每行 = key × setting × method）:
  pre_fg_exact    补全前（或原始）估计是否整对正确：f、g 共 1024 个系数逐项等于真值
  accepted        是否通过公开关系补全被接受（无接受阶段的方法为 NA）
  final_fg_exact  最终输出是否整对正确：无接受阶段的方法等于 pre_fg_exact；
                  有接受阶段但未被接受记为 0（未产生可验证输出）
  four_exact      重建后四个整数是否与真值全同（仅"有接受阶段且被接受"时有定义，否则 NA）
  false_accept    被接受但最终不正确（无接受阶段为 NA）
  no_output       有接受阶段但未被接受（无接受阶段为 NA）
  execution_error 该 (key, setting) 程序执行异常时为 1（本次 300 例全为 0）

各方法字段来源（均直接取自 results/three_group_results.json）:
  B0_raw / B1_marginal_map / C0_ifft_round / C1_bayes_coord : fg_exact, errors_f/g
  B2_guess_verify                                          : accepted, accepted_correct, errors_f/g
  C2_fft_only_ec / C3_expanded_ec                          : fg_exact(pre), accepted_by_completion,
                                                             completed_fg_exact, completed_four_exact,
                                                             completed_errors_f/g, errors_f/g(pre)
  E_joint                                                  : joint_fg_exact(pre), accepted, fg_exact(final),
                                                             four_exact, joint_errors_f/g(pre), errors_f/g(final)
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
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
    'C2_fft_only_ec': 'C2 仅基础FFT迭代',
    'C3_expanded_ec': 'C3 扩展冗余迭代',
    'E_joint': 'E 联合方法(整数+FFT+公钥补全)',
}
HAS_ACCEPT = {'B2_guess_verify', 'C2_fft_only_ec', 'C3_expanded_ec', 'E_joint'}
NA = ''


def _b(x):
    return int(bool(x))


def unified(name, m):
    """把 JSON 中一个方法的记录映射为统一字段。"""
    u = {'pre_fg_exact': NA, 'accepted': NA, 'final_fg_exact': NA, 'four_exact': NA,
         'false_accept': NA, 'no_output': NA, 'pre_errors_f': NA, 'pre_errors_g': NA,
         'final_errors_f': NA, 'final_errors_g': NA, 'iterations': NA}
    if name in ('B0_raw', 'B1_marginal_map', 'C0_ifft_round', 'C1_bayes_coord'):
        ok = _b(m['fg_exact'])
        u.update(pre_fg_exact=ok, final_fg_exact=ok, pre_errors_f=m.get('errors_f'),
                 pre_errors_g=m.get('errors_g'), final_errors_f=m.get('errors_f'),
                 final_errors_g=m.get('errors_g'))
    elif name == 'B2_guess_verify':
        acc = _b(m['accepted'])
        corr = _b(m.get('accepted_correct', False))
        final = _b(acc and corr)
        u.update(pre_fg_exact=final, accepted=acc, final_fg_exact=final,
                 false_accept=_b(acc and not corr), no_output=_b(not acc),
                 pre_errors_f=m.get('errors_f'), pre_errors_g=m.get('errors_g'),
                 final_errors_f=m.get('errors_f') if acc else NA,
                 final_errors_g=m.get('errors_g') if acc else NA)
    elif name in ('C2_fft_only_ec', 'C3_expanded_ec'):
        acc = _b(m.get('accepted_by_completion', False))
        final = _b(m.get('completed_fg_exact', False))
        u.update(pre_fg_exact=_b(m['fg_exact']), accepted=acc, final_fg_exact=final,
                 four_exact=_b(m.get('completed_four_exact', False)) if acc else NA,
                 false_accept=_b(acc and not final), no_output=_b(not acc),
                 pre_errors_f=m.get('errors_f'), pre_errors_g=m.get('errors_g'),
                 final_errors_f=m.get('completed_errors_f') if acc else NA,
                 final_errors_g=m.get('completed_errors_g') if acc else NA,
                 iterations=m.get('iterations'))
    elif name == 'E_joint':
        acc = _b(m['accepted'])
        final = _b(m['fg_exact'])
        u.update(pre_fg_exact=_b(m['joint_fg_exact']), accepted=acc, final_fg_exact=final,
                 four_exact=_b(m['four_exact']) if acc else NA,
                 false_accept=_b(acc and not final), no_output=_b(not acc),
                 pre_errors_f=m.get('joint_errors_f'), pre_errors_g=m.get('joint_errors_g'),
                 final_errors_f=m.get('errors_f') if acc else NA,
                 final_errors_g=m.get('errors_g') if acc else NA,
                 iterations=m.get('iterations'))
    else:
        raise KeyError(name)
    it = u['iterations']
    if isinstance(it, list):
        u['iterations'] = int(sum(it))
    return u


def _flat(it):
    if isinstance(it, list):
        return int(sum(it))
    return it


def _pct(x):
    return round(100.0 * x, 2)


def _p95(vals):
    vals = [v for v in vals if v is not None and not (isinstance(v, float) and np.isnan(v))]
    return round(float(np.percentile(vals, 95)), 2) if vals else NA


def _num(x, nd=2):
    if x is None or x == NA:
        return NA
    x = float(x)
    if np.isnan(x):
        return NA
    return round(x, nd)


def _pair_sum(a, b):
    if a is None or b is None or a == NA or b == NA:
        return None
    return int(a) + int(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', default=str(ROOT / 'results' / 'three_group_results.json'))
    ap.add_argument('--outdir', default=str(ROOT))
    args = ap.parse_args()
    data = json.load(open(args.input))
    records = data['records']
    outdir = Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)

    per_rows = []
    for r in records:
        has_methods = 'methods' in r
        for name in ORDER:
            m = r.get('methods', {}).get(name) if has_methods else None
            base = {'key': r.get('key'), 'setting': r.get('setting'),
                    'p01': r.get('p01'), 'p10': r.get('p10'), 'group': GROUP[name],
                    'method': name, 'execution_error': 0 if m is not None else 1}
            if m is None:
                row = dict(base, pre_fg_exact=NA, accepted=NA, final_fg_exact=NA, four_exact=NA,
                           false_accept=NA, no_output=NA, pre_errors_f=NA, pre_errors_g=NA,
                           final_errors_f=NA, final_errors_g=NA, seconds=NA, iterations=NA,
                           enumerated_f=NA, enumerated_g=NA)
            else:
                u = unified(name, m)
                row = dict(base, **{k: (NA if v is None else v) for k, v in u.items()})
                row['seconds'] = round(float(m.get('seconds', float('nan'))), 4)
                row['enumerated_f'] = m.get('enumerated_f', NA)
                row['enumerated_g'] = m.get('enumerated_g', NA)
                row['iterations'] = NA if u['iterations'] == NA else _flat(u['iterations'])
            per_rows.append(row)

    per_fields = ['key', 'setting', 'p01', 'p10', 'group', 'method',
                  'pre_fg_exact', 'accepted', 'final_fg_exact', 'four_exact', 'false_accept',
                  'no_output', 'execution_error', 'pre_errors_f', 'pre_errors_g',
                  'final_errors_f', 'final_errors_g', 'seconds', 'iterations',
                  'enumerated_f', 'enumerated_g']
    with open(outdir / 'per_case.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=per_fields)
        w.writeheader()
        w.writerows(per_rows)

    settings = sorted({r['setting'] for r in per_rows if r['setting'] is not None})
    summary_fields = ['setting', 'p01', 'p10', 'group', 'method', 'label', 'n', 'execution_errors',
                      'pre_fg_exact_n', 'pre_rate', 'accepted_n', 'final_fg_exact_n', 'final_rate',
                      'four_exact_n', 'false_accept_n', 'no_output_n',
                      'mean_final_errors_pair', 'median_final_errors_pair', 'mean_pre_errors_pair',
                      'mean_seconds', 'median_seconds', 'p95_seconds', 'mean_iterations']
    summary = []
    for s in settings:
        sub = [x for x in per_rows if x['setting'] == s]
        p01 = sub[0]['p01']; p10 = sub[0]['p10']
        for name in ORDER:
            rows = [x for x in sub if x['method'] == name]
            n = len(rows)
            errs = sum(x['execution_error'] for x in rows)
            pre_n = sum(1 for x in rows if x['pre_fg_exact'] == 1)
            fin_n = sum(1 for x in rows if x['final_fg_exact'] == 1)
            has_acc = name in HAS_ACCEPT
            pre_pairs = [_pair_sum(x['pre_errors_f'], x['pre_errors_g']) for x in rows]
            pre_pairs = [v for v in pre_pairs if v is not None]
            fin_pairs = [_pair_sum(x['final_errors_f'], x['final_errors_g']) for x in rows]
            fin_pairs = [v for v in fin_pairs if v is not None]
            secs = [float(x['seconds']) for x in rows if x['seconds'] != NA]
            its = [int(x['iterations']) for x in rows if x['iterations'] != NA]
            row = {
                'setting': s, 'p01': p01, 'p10': p10, 'group': GROUP[name], 'method': name,
                'label': LABEL[name], 'n': n, 'execution_errors': errs,
                'pre_fg_exact_n': pre_n, 'pre_rate': round(pre_n / n, 6) if n else NA,
                'accepted_n': sum(1 for x in rows if x['accepted'] == 1) if has_acc else NA,
                'final_fg_exact_n': fin_n, 'final_rate': round(fin_n / n, 6) if n else NA,
                'four_exact_n': sum(1 for x in rows if x['four_exact'] == 1) if has_acc else NA,
                'false_accept_n': sum(1 for x in rows if x['false_accept'] == 1) if has_acc else NA,
                'no_output_n': sum(1 for x in rows if x['no_output'] == 1) if has_acc else NA,
                'mean_final_errors_pair': _num(np.mean(fin_pairs)) if fin_pairs else NA,
                'median_final_errors_pair': _num(np.median(fin_pairs)) if fin_pairs else NA,
                'mean_pre_errors_pair': _num(np.mean(pre_pairs)) if pre_pairs else NA,
                'mean_seconds': _num(np.mean(secs), 4) if secs else NA,
                'median_seconds': _num(np.median(secs), 4) if secs else NA,
                'p95_seconds': _p95(secs),
                'mean_iterations': _num(np.mean(its), 2) if its else NA,
            }
            summary.append(row)

    with open(outdir / 'summary.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=summary_fields)
        w.writeheader()
        w.writerows(summary)

    lines = ['| setting | $p_{10}$ | method | n | pre 整对 | 最终整对 | 最终率 | 错误接受 | 平均最终错数 | 中位耗时 s | P95 s |',
             '|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for row in summary:
        lines.append('| {setting} | {p10:.2f} | {label} | {n} | {pre} | {fin} | {rate}% | {fa} | {err} | {med} | {p95} |'.format(
            setting=row['setting'], p10=row['p10'], label=row['label'], n=row['n'],
            pre=row['pre_fg_exact_n'], fin=row['final_fg_exact_n'],
            rate=_pct(row['final_rate']) if row['final_rate'] != NA else NA,
            fa=row['false_accept_n'], err=row['mean_final_errors_pair'],
            med=row['median_seconds'], p95=row['p95_seconds']))
    (outdir / 'summary_table.md').write_text('\n'.join(lines) + '\n')

    # 版本记录：JSON 保持原样（保留运行时哈希），本文件记录统计脚本自身版本
    meta = {
        'generated_at_utc': _dt.datetime.now(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'metrics_definition': 'per_case.csv 字段定义见 summarize.py 文件头注释',
        'results_file': str(Path(args.input).relative_to(ROOT)) if Path(args.input).is_relative_to(ROOT) else str(args.input),
        'results_sha256': hashlib.sha256(Path(args.input).read_bytes()).hexdigest(),
        'script_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(ROOT.glob('*.py'))},
        'runtime_source_sha256_in_json': data.get('source_sha256', {}),
        'runtime_antrag_source_sha256_in_json': data.get('antrag_source_sha256', {}),
        'note': 'results/three_group_results.json 未被修改；其中 source_sha256.summarize.py 是实验启动时(2026-12-17T03:18Z)'
                '磁盘上的 summarize.py v1 (4292c551...)。实验结束后 summarize.py 被修订为 v2（本文件），'
                '差异为：新建输出目录、per_case 增加 raw_errors/iterations 列(v1.1)与统一指标口径(v2)；'
                '实验数据与成功率不受影响，可由 JSON 独立复算。',
    }
    (outdir / 'summary_meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1))

    print('| setting | p10 | method | n | pre | final | rate | false_acc | mean_err | median_s | p95_s |')
    print('|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    for row in summary:
        print(f"| {row['setting']} | {row['p10']:.2f} | {row['label']} | {row['n']} | {row['pre_fg_exact_n']} | "
              f"{row['final_fg_exact_n']} | {_pct(row['final_rate'])}% | {row['false_accept_n']} | "
              f"{row['mean_final_errors_pair']} | {row['median_seconds']} | {row['p95_seconds']} |")


if __name__ == '__main__':
    main()
