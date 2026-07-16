"""Рендер свечного графика с уровнями-зонами экстрактора (M7-lite).

Один файл на символ+ТФ (data/charts/SYMBOL-TF.png, без неограниченного роста).
Только matplotlib (Agg, headless) — свечи рисуются вручную, без pandas/mplfinance."""

from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from services.md.client import Candle  # noqa: E402

from .features import Level  # noqa: E402

BG = "#131722"
FG = "#d1d4dc"
UP = "#26a69a"
DOWN = "#ef5350"
KIND_COLOR = {"support": "#4caf50", "resistance": "#ef5350", "mirror": "#ffb74d"}
KIND_SHORT = {"support": "S", "resistance": "R", "mirror": "M"}


def render_chart(
    symbol: str,
    timeframe: str,
    candles: list[Candle],
    levels: list[Level],
    price: float,
    out_dir: Path,
    max_bars: int = 96,
) -> Path:
    rows = candles[-max_bars:]
    if not rows:
        raise ValueError("Нет свечей для отрисовки")

    lo = min(c.low for c in rows)
    hi = max(c.high for c in rows)
    pad = (hi - lo) * 0.08 or 1.0
    y_min, y_max = lo - pad, hi + pad
    visible_levels = [l for l in levels if y_min <= l.price <= y_max]

    fig, ax = plt.subplots(figsize=(12, 6.5), dpi=110)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)

    # Уровни-зоны под свечами
    for level in visible_levels:
        color = KIND_COLOR.get(level.kind, FG)
        ax.axhspan(level.price - level.zone, level.price + level.zone, color=color, alpha=0.10, zorder=1)
        ax.axhline(level.price, color=color, linewidth=1.1, alpha=0.85, zorder=2)
        ax.text(
            len(rows) + 0.7,
            level.price,
            f"{level.price:g}  {KIND_SHORT.get(level.kind, '?')}·{level.touches}к·{level.strength:.2f}",
            color=color,
            fontsize=8,
            va="center",
            clip_on=False,
        )

    # Свечи
    for i, c in enumerate(rows):
        color = UP if c.close >= c.open else DOWN
        ax.plot([i, i], [c.low, c.high], color=color, linewidth=0.8, zorder=3)
        body_low = min(c.open, c.close)
        body_height = max(abs(c.close - c.open), (y_max - y_min) * 1e-4)
        ax.add_patch(
            Rectangle((i - 0.35, body_low), 0.7, body_height, facecolor=color, edgecolor=color, zorder=4)
        )

    # Текущая цена
    ax.axhline(price, color=FG, linestyle="--", linewidth=0.9, alpha=0.9, zorder=5)
    ax.text(len(rows) + 0.7, price, f"◀ {price:g}", color=FG, fontsize=9, va="center", clip_on=False)

    step = max(1, len(rows) // 8)
    ticks = list(range(0, len(rows), step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([rows[i].time.strftime("%d.%m %H:%M") for i in ticks], fontsize=8, color=FG)
    ax.tick_params(colors=FG, labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#2a2e39")
    ax.grid(color="#2a2e39", linewidth=0.4, alpha=0.6)
    ax.set_xlim(-1, len(rows) + 9)
    ax.set_ylim(y_min, y_max)
    ax.set_title(
        f"{symbol} · {timeframe} · {datetime.now():%d.%m.%Y %H:%M} · уровни: S поддержка / R сопротивление / M зеркальный (касания·сила)",
        color=FG,
        fontsize=10,
        loc="left",
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{symbol}-{timeframe}.png"
    fig.tight_layout()
    fig.savefig(out_path, facecolor=BG, bbox_inches="tight")
    plt.close(fig)
    return out_path
