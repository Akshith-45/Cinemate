"""Pure-Python SVG chart generator for synthetic recommendation-engine benchmarks."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any


_PALETTE = [
    "#2563eb",  # blue
    "#10b981",  # emerald
    "#f59e0b",  # amber
    "#ef4444",  # red
    "#8b5cf6",  # violet
    "#06b6d4",  # cyan
]


def _svg_header(width: int, height: int, title: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">',
        '  <style>',
        '    .bg { fill: #0f172a; }',
        '    .panel { fill: #111827; stroke: #334155; stroke-width: 1; }',
        '    .title { fill: #f8fafc; font: 700 16px system-ui, -apple-system, sans-serif; }',
        '    .subtitle { fill: #94a3b8; font: 400 12px system-ui, -apple-system, sans-serif; }',
        '    .label { fill: #e2e8f0; font: 500 11.5px system-ui, -apple-system, sans-serif; }',
        '    .val { fill: #cbd5e1; font: 500 10.5px ui-monospace, SFMono-Regular, monospace; }',
        '    .axis { stroke: #475569; stroke-width: 1; }',
        '    .grid { stroke: #1e293b; stroke-width: 1; stroke-dasharray: 3,3; }',
        '  </style>',
        f'  <rect class="bg" x="0" y="0" width="{width}" height="{height}" rx="10" />',
        f'  <text class="title" x="24" y="32">{html.escape(title)}</text>',
        '  <text class="subtitle" x="24" y="50">Synthetic Research Benchmark (Chronological Train/Val/Test Split, Untouched Test Set)</text>',
    ]


def _render_horizontal_bar_chart(
    rows: list[dict[str, Any]],
    series: list[tuple[str, str, str]],
    *,
    title: str,
    value_fmt: str = "{:.4f}",
    max_override: float | None = None,
) -> str:
    width = 920
    left_pad = 225
    right_pad = 80
    top_pad = 86
    bar_h = 11
    gap = 4
    group_gap = 12
    n_series = len(series)
    row_h = n_series * (bar_h + gap) + group_gap
    height = top_pad + max(len(rows), 1) * row_h + 36
    plot_w = width - left_pad - right_pad

    all_vals = [float(r[k]) for r in rows for k, _, _ in series if r.get(k) is not None]
    max_val = max_override if max_override is not None else (max(all_vals) * 1.12 if all_vals else 1.0)
    if max_val <= 0.0:
        max_val = 1.0

    lines = _svg_header(width, height, title)

    # Legend
    lx = 24
    for _, label, color in series:
        lines.append(f'  <rect x="{lx}" y="62" width="12" height="12" rx="2" fill="{color}" />')
        lines.append(f'  <text class="label" x="{lx + 18}" y="72">{html.escape(label)}</text>')
        lx += 135

    # Vertical grid lines
    for step in range(5):
        frac = step / 4.0
        gx = left_pad + frac * plot_w
        lines.append(f'  <line class="grid" x1="{gx:.1f}" y1="{top_pad - 6}" x2="{gx:.1f}" y2="{height - 24}" />')
        tick_val = max_val * frac
        lines.append(f'  <text class="val" x="{gx:.1f}" y="{height - 10}" text-anchor="middle">{value_fmt.format(tick_val)}</text>')

    y = top_pad
    for row in rows:
        mid_y = y + (n_series * (bar_h + gap)) / 2.0 + 3
        lines.append(f'  <text class="label" x="{left_pad - 10}" y="{mid_y:.1f}" text-anchor="end">{html.escape(str(row["model"]))}</text>')
        for s_idx, (key, _, color) in enumerate(series):
            val = float(row[key])
            bw = max(1.0, (val / max_val) * plot_w)
            by = y + s_idx * (bar_h + gap)
            lines.append(f'  <rect x="{left_pad}" y="{by}" width="{bw:.1f}" height="{bar_h}" rx="2" fill="{color}" />')
            lines.append(f'  <text class="val" x="{left_pad + bw + 6:.1f}" y="{by + bar_h - 1}">{value_fmt.format(val)}</text>')
        y += row_h

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _render_convergence_chart(convergence: dict[str, list[float]]) -> str:
    width = 920
    height = 460
    left_pad = 72
    right_pad = 250
    top_pad = 84
    bottom_pad = 50
    plot_w = width - left_pad - right_pad
    plot_h = height - top_pad - bottom_pad

    lines = _svg_header(width, height, "Training Loss Convergence Curves")
    lines.append(f'  <rect class="panel" x="{left_pad}" y="{top_pad}" width="{plot_w}" height="{plot_h}" />')

    non_empty = {k: v for k, v in convergence.items() if v}
    if not non_empty:
        lines.append(f'  <text class="label" x="{left_pad + 20}" y="{top_pad + 40}">No iterative loss history available.</text>')
        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    max_epochs = max(len(v) for v in non_empty.values())
    all_losses = [val for vals in non_empty.values() for val in vals]
    min_loss = min(all_losses)
    max_loss = max(all_losses)
    span = max(max_loss - min_loss, 1e-6)
    y_min = max(0.0, min_loss - 0.05 * span)
    y_max = max_loss + 0.05 * span

    for step in range(5):
        frac = step / 4.0
        gy = top_pad + (1.0 - frac) * plot_h
        val = y_min + frac * (y_max - y_min)
        lines.append(f'  <line class="grid" x1="{left_pad}" y1="{gy:.1f}" x2="{left_pad + plot_w}" y2="{gy:.1f}" />')
        lines.append(f'  <text class="val" x="{left_pad - 8}" y="{gy + 4:.1f}" text-anchor="end">{val:.3f}</text>')

    for ep_tick in range(1, max_epochs + 1, max(1, max_epochs // 5)):
        gx = left_pad + ((ep_tick - 1) / max(max_epochs - 1, 1)) * plot_w
        lines.append(f'  <text class="val" x="{gx:.1f}" y="{height - 26}" text-anchor="middle">Ep {ep_tick}</text>')

    legend_y = top_pad + 18
    for idx, (name, losses) in enumerate(non_empty.items()):
        color = _PALETTE[idx % len(_PALETTE)]
        pts = []
        for ep_idx, loss in enumerate(losses):
            px = left_pad + (ep_idx / max(len(losses) - 1, 1)) * plot_w
            py = top_pad + (1.0 - (loss - y_min) / max(y_max - y_min, 1e-6)) * plot_h
            pts.append(f"{px:.1f},{py:.1f}")
        lines.append(f'  <polyline fill="none" stroke="{color}" stroke-width="2.2" points="{" ".join(pts)}" />')
        lines.append(f'  <rect x="{left_pad + plot_w + 18}" y="{legend_y - 9}" width="12" height="12" rx="2" fill="{color}" />')
        lines.append(f'  <text class="label" x="{left_pad + plot_w + 36}" y="{legend_y + 1}">{html.escape(name)}</text>')
        lines.append(f'  <text class="val" x="{left_pad + plot_w + 36}" y="{legend_y + 15}">start {losses[0]:.3f} -> end {losses[-1]:.3f}</text>')
        legend_y += 38

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def generate_all_charts(
    results: list[dict[str, Any]],
    convergence: dict[str, list[float]],
    charts_dir: Path,
) -> dict[str, str]:
    """Generate all 5 SVG benchmark & convergence charts from actual execution outputs."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}

    ranking_svg = _render_horizontal_bar_chart(
        results,
        [
            ("precision_at_k", "Precision@K", _PALETTE[0]),
            ("recall_at_k", "Recall@K", _PALETTE[1]),
            ("ndcg_at_k", "NDCG@K", _PALETTE[2]),
        ],
        title="Ranking Metrics Comparison (Precision@K, Recall@K, NDCG@K)",
    )
    p1 = charts_dir / "ranking_metrics_comparison.svg"
    p1.write_text(ranking_svg, encoding="utf-8")
    written["ranking_metrics_comparison"] = str(p1)

    cov_div_svg = _render_horizontal_bar_chart(
        results,
        [
            ("catalog_coverage", "Catalog Coverage", _PALETTE[5]),
            ("diversity", "Intra-List Diversity", _PALETTE[4]),
        ],
        title="Catalog Coverage vs. Intra-List Diversity",
        max_override=1.05,
    )
    p2 = charts_dir / "coverage_vs_diversity.svg"
    p2.write_text(cov_div_svg, encoding="utf-8")
    written["coverage_vs_diversity"] = str(p2)

    rating_rows = [r for r in results if r.get("rmse") is not None and r.get("mae") is not None]
    err_svg = _render_horizontal_bar_chart(
        rating_rows,
        [
            ("rmse", "RMSE (Lower Better)", _PALETTE[3]),
            ("mae", "MAE (Lower Better)", _PALETTE[2]),
        ],
        title="Explicit Rating Prediction Error (RMSE & MAE)",
    )
    p3 = charts_dir / "rating_error_comparison.svg"
    p3.write_text(err_svg, encoding="utf-8")
    written["rating_error_comparison"] = str(p3)

    time_svg = _render_horizontal_bar_chart(
        results,
        [("train_time_ms", "Training Time (ms)", _PALETTE[0])],
        title="Model Training Time Comparison (Milliseconds)",
        value_fmt="{:.2f}",
    )
    p4 = charts_dir / "training_time_comparison.svg"
    p4.write_text(time_svg, encoding="utf-8")
    written["training_time_comparison"] = str(p4)

    conv_svg = _render_convergence_chart(convergence)
    p5 = charts_dir / "convergence_curves.svg"
    p5.write_text(conv_svg, encoding="utf-8")
    written["convergence_curves"] = str(p5)

    return written
