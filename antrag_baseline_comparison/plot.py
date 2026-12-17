"""从 summary.csv / per_case.csv 绘图（v2：对应统一指标口径；英文坐标标签避免中文字体问题）。"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
B_ORDER = ['B0_raw', 'B1_marginal_map', 'B2_guess_verify']
C_ORDER = ['C0_ifft_round', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec']
ORDER = B_ORDER + C_ORDER + ['E_joint']
SHORT = {'B0_raw': 'B0 raw', 'B1_marginal_map': 'B1 int-MAP', 'B2_guess_verify': 'B2 guess-verify',
         'C0_ifft_round': 'C0 iFFT', 'C1_bayes_coord': 'C1 freq-map', 'C2_fft_only_ec': 'C2 base-FFT EC',
         'C3_expanded_ec': 'C3 redundancy EC', 'E_joint': 'E joint'}
COLORS = {'B0_raw': '#9e9e9e', 'B1_marginal_map': '#607d8b', 'B2_guess_verify': '#1f77b4',
          'C0_ifft_round': '#ffcc80', 'C1_bayes_coord': '#ffb74d', 'C2_fft_only_ec': '#ff9800',
          'C3_expanded_ec': '#e64a19', 'E_joint': '#2e7d32'}


def get(summ, s, name, col):
    row = summ[(summ['setting'] == s) & (summ['method'] == name)]
    if not len(row):
        return np.nan
    v = row[col].iloc[0]
    return np.nan if pd.isna(v) or v == '' else float(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--summary', default=str(ROOT / 'summary.csv'))
    ap.add_argument('--outdir', default=str(ROOT / 'figures'))
    args = ap.parse_args()
    out = Path(args.outdir); out.mkdir(parents=True, exist_ok=True)
    summ = pd.read_csv(args.summary)
    settings = sorted(summ['setting'].unique())
    xnames = ['p10=%d%%' % int(round(summ[summ['setting'] == s]['p10'].iloc[0] * 100)) for s in settings]

    # ---- 图 1：最终整对成功率（final_fg_exact / n） ----
    fig, ax = plt.subplots(figsize=(11, 4.6), dpi=160)
    width = 0.9 / len(ORDER)
    for i, name in enumerate(ORDER):
        vals = [100 * get(summ, s, name, 'final_rate') for s in settings]
        pos = np.arange(len(settings)) - 0.45 + width * (i + 0.5)
        bars = ax.bar(pos, vals, width=width, color=COLORS[name], label=SHORT[name],
                      edgecolor='black', linewidth=0.3)
        for b, v in zip(bars, vals):
            if not np.isnan(v) and v > 0:
                ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f'{v:.0f}', ha='center', va='bottom', fontsize=6.5)
    ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('Final fg-exact success rate (% of keys)')
    ax.set_ylim(0, 112)
    ax.set_title('Antrag-512: final success rate by observation group (100 keys per setting)')
    ax.legend(ncol=4, fontsize=7.5, loc='upper center', bbox_to_anchor=(0.5, -0.12), frameon=False)
    ax.grid(axis='y', alpha=.3)
    fig.tight_layout(); fig.savefig(out / 'success_rates.png', bbox_inches='tight'); plt.close(fig)

    # ---- 图 2：补全前估计的残余错数 与 记录耗时 ----
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), dpi=160)
    ax = axes[0]
    for name in ['B0_raw', 'B1_marginal_map', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec']:
        means = [get(summ, s, name, 'mean_pre_errors_pair') for s in settings]
        ax.plot(np.arange(len(settings)), means, marker='o', color=COLORS[name], label=SHORT[name])
    ax.set_yscale('log'); ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('Mean wrong coefficients per pair (pre-completion, f+g of 1024)')
    ax.set_title('Residual errors of pre-completion estimates\n(E joint: 0 on all 300 cases)')
    ax.grid(alpha=.3); ax.legend(fontsize=7.5)

    ax = axes[1]
    for name in ['B1_marginal_map', 'B2_guess_verify', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec', 'E_joint']:
        vals = [get(summ, s, name, 'median_seconds') for s in settings]
        ax.plot(np.arange(len(settings)), vals, marker='o', color=COLORS[name], label=SHORT[name])
    ax.set_yscale('log'); ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('Median seconds per key (recorded scope, see README)')
    ax.set_title('Recorded cost (12 parallel workers on 16 cores)')
    ax.grid(alpha=.3); ax.legend(fontsize=7.5)
    fig.tight_layout(); fig.savefig(out / 'errors_and_time.png', bbox_inches='tight'); plt.close(fig)

    # ---- 图 3：补全前 / 补全新增 的阶段贡献（C2、C3、E） ----
    fig, ax = plt.subplots(figsize=(8.5, 4.4), dpi=160)
    methods = ['C2_fft_only_ec', 'C3_expanded_ec', 'E_joint']
    width = 0.26
    for i, name in enumerate(methods):
        pre = np.array([get(summ, s, name, 'pre_rate') * 100 for s in settings])
        fin = np.array([get(summ, s, name, 'final_rate') * 100 for s in settings])
        pos = np.arange(len(settings)) - 0.26 + width * i
        ax.bar(pos, pre, width=width, color=COLORS[name], edgecolor='black', linewidth=0.3,
               label=f'{SHORT[name]}: pre-completion')
        ax.bar(pos, fin - pre, width=width, bottom=pre, color=COLORS[name], alpha=0.45,
               hatch='///', edgecolor='black', linewidth=0.3,
               label=f'{SHORT[name]}: added by completion')
        for x, p, f in zip(pos, pre, fin):
            ax.text(x, f + 1.5, f'{f:.0f}', ha='center', va='bottom', fontsize=7)
    ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('fg-exact rate (% of keys)')
    ax.set_ylim(0, 115)
    ax.set_title('Stage contribution: pre-completion candidates vs completion-added successes')
    ax.legend(ncol=3, fontsize=7, loc='upper center', bbox_to_anchor=(0.5, -0.12), frameon=False)
    ax.grid(axis='y', alpha=.3)
    fig.tight_layout(); fig.savefig(out / 'stage_contribution.png', bbox_inches='tight'); plt.close(fig)
    print('wrote', out / 'success_rates.png', out / 'errors_and_time.png', out / 'stage_contribution.png')


if __name__ == '__main__':
    main()
