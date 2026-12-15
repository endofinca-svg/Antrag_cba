"""Optional figure for the paired archive only. Requires Matplotlib."""
from pathlib import Path
from statistics import median
from matplotlib import pyplot as plt
from analyze import counts, P10

HERE = Path(__file__).resolve().parent
paired, _ = counts()
series = [[tuple(map(sum, zip(paired[s, k, "f"], paired[s, k, "g"])))
           for k in range(20)] for s in range(3)]

ink = "#142B40"
muted = "#475F73"
orange = "#A3470F"
blue = "#235A9B"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                     "text.color": ink, "axes.labelcolor": muted,
                     "xtick.color": muted, "ytick.color": ink})
fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.35), gridspec_kw={"width_ratios": [1.12, 1]})
fig.subplots_adjust(left=.075, right=.974, wspace=.16, bottom=.234, top=.703)
fig.text(.032, .912, "Antrag-512   /   Paired observations", fontsize=17, weight="bold")
fig.text(.033, .842, "20 pairs per setting   •   1,024 coefficients per pair   •   "
         "Fixed 0 → 1 probability of 0.1%   •   Points show individual observations", color=muted)
for ax, name, field, limit, ticks, color in [
        (axes[0], "Integer MAP   /   Wrong coefficients per pair", 1, 200, range(0, 201, 40), orange),
        (axes[1], "Joint method   /   Sum of internal times (s)", 4, 10, range(0, 11, 2), blue)]:
    ax.set_ylim(-.49, 2.51)
    ax.set_xlim(0, limit)
    ax.set_title(name, loc="left", weight="bold", fontsize=11, pad=12)
    ax.set_xticks(list(ticks))
    ax.set_yticks([2, 1, 0], [f"{p:.0%}" for p in P10])
    ax.grid(axis="x", color="#DAE4EA", lw=.7, zorder=0)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.tick_params(length=0, pad=6)
    for s, pairs in enumerate(series):
        y = 2-s
        values = [pair[field] for pair in pairs]
        center = median(values)
        # The jitter is deterministic, with the same y offset for each ID in both panels.
        ax.scatter(values, [y + ((i*7) % 20 - 9.5)*.019 for i in range(20)],
                   s=19, color=color, alpha=.68, edgecolors="none", zorder=3)
        ax.vlines(center, y-.225, y+.225, lw=1.7, color=ink, zorder=4)
        ax.text(center, y+.275, f"{center:g}" if field==1 else f"{center:.2f}",
                fontsize=9, ha="center", weight="bold")
fig.text(.032, .082, "Rows show 1 → 0 probability. Dark marks show medians. "
         "Times are internal measurements for f and g only.", fontsize=9, color=muted)
fig.savefig(HERE / "paired.png", dpi=180, facecolor="white")
