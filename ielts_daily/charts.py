from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Polygon  # noqa: E402


def make_chart(chart, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11, 6.3), layout="constrained")
    x, width = list(range(len(chart["groups"]))), 0.36
    for shift, values, color, year in [(-width / 2, chart["old"], "#83c5ed", chart["years"][0]),
                                       (width / 2, chart["new"], "#1263a0", chart["years"][1])]:
        bars = ax.bar([n + shift for n in x], values, width, label=str(year), color=color)
        ax.bar_label(bars, padding=4)
    ax.set_xticks(x, chart["groups"])
    ax.set_xlabel("Age group (years)")
    ax.set_ylabel(chart["ylabel"])
    ax.set_title(chart["title"], pad=20, fontsize=12, wrap=True)
    ax.set_ylim(0, max(chart["new"] + chart["old"]) * 1.23)
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)
    ax.legend(title="Year")
    fig.text(0.99, 0.005, "Synthetic data for IELTS practice", ha="right", fontsize=8, color="#555555")
    fig.savefig(output, dpi=160)
    plt.close(fig)
    return output


def make_profile(output):
    """Vector-drawn book/pencil mark; generated locally, no external assets."""
    fig, ax = plt.subplots(figsize=(5, 5))
    fig.patch.set_facecolor("#eef8fa")
    ax.set(xlim=(0, 1), ylim=(0, 1), aspect="equal")
    ax.axis("off")
    ax.add_patch(Circle((0.5, 0.5), 0.48, color="#116591"))
    for i in range(100):
        ax.add_patch(Circle((0.5, 0.5), .47 * (1 - i / 140), color=(.06, .40 + i / 500, .57)))
    ax.add_patch(Polygon([[.22, .42], [.22, .70], [.47, .64], [.5, .60], [.53, .64],
                         [.78, .70], [.78, .42], [.53, .37], [.5, .34], [.47, .37]],
                        facecolor="white"))
    ax.plot([.5, .5], [.38, .60], color="#116591", linewidth=3)
    ax.plot([.65, .80], [.53, .77], color="white", linewidth=7, solid_capstyle="round")
    ax.text(.5, .23, "IELTS", color="white", weight="bold", size=32, ha="center")
    fig.savefig(output, dpi=160, bbox_inches="tight", pad_inches=.1)
    plt.close(fig)
