"""从 per_case.csv / summary.csv 绘图（纯英文坐标标签，避免中文字体问题）。"""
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
         'C0_ifft_round': 'C0 iFFT', 'C1_bayes_coord': 'C1 freq-map', 'C2_fft_only_ec': 'C2 fft-EC',
         'C3_expanded_ec': 'C3 expanded-EC', 'E_joint': 'E joint'}
COLORS = {'B0_raw': '#9e9e9e', 'B1_marginal_map': '#607d8b', 'B2_guess_verify': '#1f77b4',
          'C0_ifft_round': '#ffcc80', 'C1_bayes_coord': '#ffb74d', 'C2_fft_only_ec': '#ff9800',
          'C3_expanded_ec': '#e64a19', 'E_joint': '#2e7d32'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--summary', default=str(ROOT / 'summary.csv'))
    ap.add_argument('--per-case', default=str(ROOT / 'per_case.csv'))
    ap.add_argument('--outdir', default=str(ROOT / 'figures'))
    args = ap.parse_args()
    out = Path(args.outdir); out.mkdir(parents=True, exist_ok=True)
    summ = pd.read_csv(args.summary)
    per = pd.read_csv(args.per_case)
    settings = sorted(summ['setting'].unique())
    p10s = [summ[summ['setting'] == s]['p10'].iloc[0] for s in settings]
    xnames = [f'p10={int(round(p*100))}%' for p in p10s]

    # ---- 图 1：成功率 ----
    fig, ax = plt.subplots(figsize=(11, 4.6), dpi=160)
    width = 0.9 / len(ORDER)
    for i, name in enumerate(ORDER):
        vals = []
        for s in settings:
            row = summ[(summ['setting'] == s) & (summ['method'] == name)]
            vals.append(100 * float(row['success_rate'].iloc[0]) if len(row) else np.nan)
        pos = np.arange(len(settings)) - 0.45 + width * (i + 0.5)
        bars = ax.bar(pos, vals, width=width, color=COLORS[name], label=SHORT[name],
                      edgecolor='black', linewidth=0.3)
        for b, v in zip(bars, vals):
            if not np.isnan(v) and v > 0:
                ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f'{v:.0f}', ha='center', va='bottom', fontsize=6.5)
    ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('Success rate (% of keys, fg exact)')
    ax.set_ylim(0, 112)
    ax.set_title('Antrag-512: success rate by observation group (100 keys per setting)')
    ax.legend(ncol=4, fontsize=7.5, loc='upper center', bbox_to_anchor=(0.5, -0.12), frameon=False)
    ax.grid(axis='y', alpha=.3)
    fig.tight_layout(); fig.savefig(out / 'success_rates.png', bbox_inches='tight'); plt.close(fig)

    # ---- 图 2：误差（估计值本身）与耗时 ----
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), dpi=160)
    ax = axes[0]
    raw_methods = ['B0_raw', 'B1_marginal_map', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec']
    for name in raw_methods:
        means = []
        for s in settings:
            row = summ[(summ['setting'] == s) & (summ['method'] == name)]
            val = row['mean_errors_pair'].iloc[0] if len(row) else np.nan
            means.append(float(val) if pd.notna(val) and str(val) != '' else np.nan)
        ax.plot(np.arange(len(settings)), means, marker='o', color=COLORS[name], label=SHORT[name])
    ax.set_yscale('log'); ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('Mean wrong coefficients per pair (f+g of 1024, final output)')
    ax.set_title('Residual errors (E joint: 0 on all 300 cases)'); ax.grid(alpha=.3); ax.legend(fontsize=7.5)

    ax = axes[1]
    time_methods = ['B1_marginal_map', 'B2_guess_verify', 'C1_bayes_coord', 'C2_fft_only_ec', 'C3_expanded_ec', 'E_joint']
    for name in time_methods:
        vals = []
        for s in settings:
            row = summ[(summ['setting'] == s) & (summ['method'] == name)]
            vals.append(float(row['median_seconds'].iloc[0]) if len(row) else np.nan)
        ax.plot(np.arange(len(settings)), vals, marker='o', color=COLORS[name], label=SHORT[name])
    ax.set_yscale('log'); ax.set_xticks(np.arange(len(settings))); ax.set_xticklabels(xnames)
    ax.set_ylabel('Median seconds per key (sum over both polynomials)')
    ax.set_title('Observed cost (12 parallel workers on 16 cores)'); ax.grid(alpha=.3); ax.legend(fontsize=7.5)
    fig.tight_layout(); fig.savefig(out / 'errors_and_time.png', bbox_inches='tight'); plt.close(fig)
    print('wrote', out / 'success_rates.png', out / 'errors_and_time.png')


if __name__ == '__main__':
    main()
