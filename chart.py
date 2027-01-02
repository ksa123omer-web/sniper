"""رسم الصفقة على الشموع: الدخول والوقف والهدف، ومناطق النموذج نفسه. يرجع صورة PNG"""
import datetime as dt, io
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

matplotlib.rcParams["font.family"] = "DejaVu Sans"
RIYADH = ZoneInfo("Asia/Riyadh")
UP, DOWN, GRID, INK = "#26a69a", "#ef5350", "#232a37", "#d6dbe6"
COLORS = {"zone": "#5b8def", "old": "#b388ff", "line": "#ffb74d"}

TAG = dict(boxstyle="round,pad=.15", fc="#131722", ec="none", alpha=.8)

def num(x):
    return f"{x:,.2f}" if x >= 10 else f"{x:.4f}"

def draw(title, bars, entry=None, stop=None, target=None, since=None, marks=(), sub="", q=900):
    """marks: ("zone"|"old", وقت البداية، أسفل، أعلى، اسم) أو ("line", وقت، سعر، وقت، سعر، اسم) أو ("dot", وقت، سعر، اسم)"""
    first = min([m[1] for m in marks] + [since or bars[-1][0]])
    need = sum(b[0] >= first for b in bars) + 6
    bars = bars[-max(50, min(need, 110)):]
    n, pos = len(bars), {b[0]: i for i, b in enumerate(bars)}
    def x(t):
        if t in pos:
            return pos[t]
        return next((i for i, b in enumerate(bars) if b[0] >= t), n - 1)
    fig, ax = plt.subplots(figsize=(8, 6.4), dpi=130, facecolor="#131722")
    ax.set_facecolor("#131722")
    for i, b in enumerate(bars):
        c = UP if b[4] >= b[1] else DOWN
        ax.vlines(i, b[3], b[2], color=c, lw=1)
        ax.add_patch(Rectangle((i - .35, min(b[1], b[4])), .7, max(abs(b[4] - b[1]), (b[2] - b[3]) * .02), color=c))
    end, labels = n + 7, []
    for m in marks:
        if m[0] in ("zone", "old"):
            c = COLORS[m[0]]
            ax.add_patch(Rectangle((x(m[1]), m[2]), n - x(m[1]), m[3] - m[2], fc=c, alpha=.22, ec=c, lw=1))
            ax.text(x(m[1]) + .3, m[3], m[4], color=c, fontsize=10, va="bottom", ha="left", parse_math=False, zorder=9, bbox=TAG)
        elif m[0] == "line":
            a = x(m[1])
            ax.plot([a, x(m[3]) if m[3] else n], [m[2], m[4]], color=COLORS["line"], lw=1.3, ls="--")
            ax.text(a, m[2], m[5], color=COLORS["line"], fontsize=10, va="bottom", ha="left", parse_math=False, zorder=9, bbox=TAG)
        else:
            ax.plot(x(m[1]), m[2], "o", ms=9, mfc="none", mec="#ffeb3b", mew=1.8)
            ax.annotate(m[3], (x(m[1]), m[2]), xytext=(0, -12), textcoords="offset points", color="#ffeb3b",
                        fontsize=10, ha="center", va="top", zorder=9, bbox=TAG)
    if entry:
        s = x(since) if since in pos or since is None else min(n - 1, x(since))
        s = s if since else n - 1
        ax.add_patch(Rectangle((s, entry), end - s, target - entry, fc=UP, alpha=.16))
        ax.add_patch(Rectangle((s, stop), end - s, entry - stop, fc=DOWN, alpha=.16))
        for name, p, c in (("الهدف", target, UP), ("الدخول", entry, INK), ("الوقف", stop, DOWN)):
            ax.hlines(p, s, end, color=c, lw=1.3)
            labels.append((name, p, c))
    span = [b[3] for b in bars] + [b[2] for b in bars] + [p for _, p, _ in labels]
    for m in marks:
        span += [m[2], m[3]] if m[0] in ("zone", "old") else [m[2]]
    lo, hi = min(span), max(span)
    pad = (hi - lo) * .08 or hi * .01
    ax.set_xlim(-1, end)
    ax.set_ylim(lo - pad, hi + pad)
    for name, p, c in labels:
        ax.annotate(f"{name} {num(p)}", (end, p), xytext=(6, 0), textcoords="offset points", color=c,
                    fontsize=11, va="center", ha="left", annotation_clip=False, parse_math=False)
    step = max(1, n // 6)
    ax.set_xticks(range(0, n, step))
    ax.set_xticklabels([dt.datetime.fromtimestamp(bars[i][0], RIYADH).strftime("%H:%M") for i in range(0, n, step)])
    ax.tick_params(colors="#8a93a6", labelsize=9, length=0)
    ax.grid(color=GRID, lw=.6)
    ax.set_axisbelow(True)
    for sp in ax.spines.values():
        sp.set_visible(False)
    fig.text(.97, .955, title, color="white", fontsize=14, ha="right", va="center", parse_math=False)
    fig.text(.97, .915, sub or f"شموع {q // 60} دقيقة، بتوقيت الرياض", color="#8a93a6", fontsize=10, ha="right", va="center", parse_math=False)
    fig.subplots_adjust(left=.075, right=.83, top=.885, bottom=.06)
    out = io.BytesIO()
    fig.savefig(out, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    return out.getvalue()
