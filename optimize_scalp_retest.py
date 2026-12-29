"""
OPTIMIZADOR CUANTITATIVO MULTI-NÚCLEO PARA SCALP-SURFER SMC (OPCIÓN B: RETESTEO POST-CHOCH)
Ejecuta Grid Search paralelo para calibrar R:R, Porcentaje de Pullback (38.2%, 50%, 61.8%),
Lookback Swing, Tiempo de Espera de Retesteo y Colchón de SL.
Genera tablas de líderes, heatmaps, scatter plots de riesgo-retorno y exporta config_scalp_retest_<SYMBOL>.json.
"""

import argparse
import itertools
import json
import os
import sys
import multiprocessing
from datetime import datetime

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    plt = None
import numpy as np
import pandas as pd

from backtest_scalp import prepare_scalp_data
from backtest_scalp_retest import run_retest_backtest

# Variables globales de trabajador para evitar serializar el DataFrame en cada tarea
_global_merged = None
_global_symbol = None
_global_capital = None
_global_risk = None
_global_use_session = None
_global_use_1h = None
_global_use_news = None
_global_market = None


def init_worker(merged_df, symbol, capital, risk, use_session, use_1h, use_news=True, market="forex"):
    """Inicializa la memoria compartida de cada proceso trabajador."""
    global _global_merged, _global_symbol, _global_capital, _global_risk, _global_use_session, _global_use_1h, _global_use_news, _global_market
    _global_merged = merged_df
    _global_symbol = symbol
    _global_capital = capital
    _global_risk = risk
    _global_use_session = use_session
    _global_use_1h = use_1h
    _global_use_news = use_news
    _global_market = market


def evaluate_combination(params):
    """Evalúa una sola combinación de parámetros sobre los datos pre-calculados."""
    rr, pullback_pct, lookback, max_wait, sl_mult, cooldown, choch_wait = params

    df_trades, final_cap = run_retest_backtest(
        _global_merged,
        symbol=_global_symbol,
        initial_capital=_global_capital,
        risk_pct=_global_risk,
        rr=rr,
        lookback_swing=lookback,
        max_choch_wait=choch_wait,
        pullback_pct=pullback_pct,
        max_pullback_wait=max_wait,
        sl_atr_mult=sl_mult,
        cooldown_bars=cooldown,
        use_session_filter=_global_use_session,
        use_1h_filter=_global_use_1h,
        use_news_filter=_global_use_news,
        market=_global_market,
    )

    total_trades = len(df_trades)
    if total_trades == 0:
        return {
            "rr": rr,
            "pullback_pct": pullback_pct,
            "lookback": lookback,
            "max_wait": max_wait,
            "choch_wait": choch_wait,
            "sl_mult": sl_mult,
            "cooldown": cooldown,
            "trades": 0,
            "win_rate": 0.0,
            "pf": 0.0,
            "net_r": 0.0,
            "return_pct": 0.0,
            "max_dd": 0.0,
            "calmar": 0.0,
            "score": -999.0,
        }

    wins = len(df_trades[df_trades["result"] == "WIN"])
    win_rate = (wins / total_trades) * 100.0
    net_r = df_trades["pnl_r"].sum()

    gross_win = df_trades[df_trades["pnl_r"] > 0]["pnl_r"].sum()
    gross_loss = abs(df_trades[df_trades["pnl_r"] < 0]["pnl_r"].sum())
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else 99.0

    return_pct = ((final_cap - _global_capital) / _global_capital) * 100.0

    peak = _global_capital
    max_dd = 0.0
    for _, t in df_trades.iterrows():
        cap = t["capital"]
        peak = max(peak, cap)
        dd = (peak - cap) / peak * 100.0
        max_dd = max(max_dd, dd)

    calmar = (return_pct / max_dd) if max_dd > 0 else 0.0

    # Sharpe y Sortino Ratio
    rets = df_trades["pnl_r"].values
    if total_trades > 1:
        mean_r = np.mean(rets)
        std_r = np.std(rets, ddof=1)
        downside_r = np.minimum(rets, 0.0)
        downside_std = np.sqrt(np.mean(downside_r ** 2))
        ann_factor = np.sqrt(min(252, total_trades))
        sharpe = round(float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round(float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    # Penalizar muestras < 30 trades para evitar sobreajuste estadístico
    penalty = 0.5 if total_trades < 30 else 1.0
    score = (profit_factor * 10.0 + return_pct - (max_dd * 0.5)) * penalty

    return {
        "rr": rr,
        "pullback_pct": pullback_pct,
        "lookback": lookback,
        "max_wait": max_wait,
        "choch_wait": choch_wait,
        "sl_mult": sl_mult,
        "cooldown": cooldown,
        "trades": total_trades,
        "win_rate": round(win_rate, 2),
        "pf": round(profit_factor, 2),
        "net_r": round(net_r, 1),
        "return_pct": round(return_pct, 2),
        "max_dd": round(max_dd, 2),
        "calmar": round(calmar, 2),
        "sharpe": sharpe,
        "sortino": sortino,
        "score": round(score, 2),
    }


def generate_visualizations(df_results: pd.DataFrame, symbol: str, output_dir: str):
    """Genera gráficos de mapa de calor y análisis riesgo/retorno."""
    if not HAS_MATPLOTLIB:
        return None, None

    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "_").replace(".", "_")

    # 1. Mapa de Calor: Pullback Pct vs. R:R (Promedio de Profit Factor)
    pivot_pf = df_results.pivot_table(
        index="pullback_pct", columns="rr", values="pf", aggfunc="mean"
    )

    fig, ax = plt.subplots(figsize=(8, 6), dpi=140)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")

    im = ax.imshow(pivot_pf.values, cmap="viridis", aspect="auto")
    cbar = fig.colorbar(im, ax=ax)
    cbar.ax.yaxis.set_tick_params(color="#b2b5be")
    plt.setp(plt.getp(cbar.ax.axes, 'yticklabels'), color='#b2b5be')
    cbar.set_label("Profit Factor Medio", color="white", fontsize=9)

    ax.set_xticks(range(len(pivot_pf.columns)))
    ax.set_xticklabels([f"1:{col}" for col in pivot_pf.columns], color="#b2b5be")
    ax.set_yticks(range(len(pivot_pf.index)))
    ax.set_yticklabels([f"{int(idx*100)}%" for idx in pivot_pf.index], color="#b2b5be")

    for i in range(len(pivot_pf.index)):
        for j in range(len(pivot_pf.columns)):
            val = pivot_pf.values[i, j]
            if not np.isnan(val):
                ax.text(j, i, f"{val:.2f}", ha="center", va="center",
                        color="white" if val < (pivot_pf.values.max() * 0.75) else "black",
                        fontweight="bold", fontsize=9)

    ax.set_title(f"Sensibilidad RETESTEO POST-CHOCH ({symbol})\nMapa de Calor: % Pullback vs. Ratio R:R (Profit Factor)",
                 color="white", fontweight="bold", fontsize=11, pad=12)
    ax.set_xlabel("Ratio Riesgo : Beneficio (R:R)", color="#b2b5be", fontsize=9)
    ax.set_ylabel("Nivel de Pullback / Descuento", color="#b2b5be", fontsize=9)
    plt.tight_layout()

    heatmap_path = os.path.join(output_dir, f"heatmap_retest_{sym_clean}.png")
    fig.savefig(heatmap_path, facecolor=fig.get_facecolor())
    plt.close(fig)

    # 2. Scatter Plot: Retorno vs. Max Drawdown
    fig2, ax2 = plt.subplots(figsize=(8, 5.5), dpi=140)
    fig2.patch.set_facecolor("#131722")
    ax2.set_facecolor("#131722")

    scatter = ax2.scatter(
        df_results["max_dd"],
        df_results["return_pct"],
        c=df_results["pf"],
        cmap="coolwarm",
        s=df_results["trades"] * 0.35,
        alpha=0.75,
        edgecolors="#2a2e39"
    )
    cbar2 = fig2.colorbar(scatter, ax=ax2)
    cbar2.ax.yaxis.set_tick_params(color="#b2b5be")
    plt.setp(plt.getp(cbar2.ax.axes, 'yticklabels'), color='#b2b5be')
    cbar2.set_label("Profit Factor", color="white", fontsize=9)

    best_row = df_results.iloc[0]
    ax2.scatter(
        [best_row["max_dd"]],
        [best_row["return_pct"]],
        color="#00e676",
        s=180,
        marker="*",
        label=f"Mejor Setup (PF {best_row['pf']} | Ret {best_row['return_pct']}%)",
        zorder=5
    )

    ax2.set_title(f"Frontera Riesgo vs. Retorno - Retesteo Post-CHoCH ({symbol})\nTamaño = Cantidad de Operaciones",
                  color="white", fontweight="bold", fontsize=11)
    ax2.set_xlabel("Max Drawdown (%)", color="#b2b5be", fontsize=9)
    ax2.set_ylabel("Retorno Total (%)", color="#b2b5be", fontsize=9)
    ax2.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
    ax2.tick_params(colors="#b2b5be", labelsize=8)
    for spine in ax2.spines.values():
        spine.set_color("#363a45")
    ax2.legend(loc="upper left", facecolor="#1e222d", edgecolor="#363a45", labelcolor="white")
    plt.tight_layout()

    scatter_path = os.path.join(output_dir, f"scatter_risk_return_retest_{sym_clean}.png")
    fig2.savefig(scatter_path, facecolor=fig2.get_facecolor())
    plt.close(fig2)

    return heatmap_path, scatter_path


def generate_html_report(df_results: pd.DataFrame, symbol: str, output_dir: str, heatmap_path: str, scatter_path: str) -> str:
    """Genera un reporte interactivo en HTML con tabla ordenable y gráficos embebidos."""
    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "_").replace(".", "_")
    html_path = os.path.join(output_dir, f"report_retest_{sym_clean}.html")

    best = df_results.iloc[0]
    total_eval = len(df_results)

    rel_heatmap = os.path.basename(heatmap_path) if heatmap_path else ""
    rel_scatter = os.path.basename(scatter_path) if scatter_path else ""

    rows_html = []
    for idx, row in df_results.iterrows():
        rank = idx + 1
        is_top = 'style="background: rgba(0, 230, 118, 0.12); font-weight: bold;"' if rank == 1 else ""
        pf_color = "#00e676" if row["pf"] >= 1.05 else ("#ffeb3b" if row["pf"] >= 1.0 else "#ff5252")
        ret_color = "#00e676" if row["return_pct"] > 0 else "#ff5252"
        dd_color = "#00e676" if row["max_dd"] < 10 else ("#ffeb3b" if row["max_dd"] < 18 else "#ff5252")

        rows_html.append(f"""
        <tr {is_top}>
            <td>{rank}</td>
            <td><strong>1:{row['rr']}</strong></td>
            <td>{int(row['pullback_pct']*100)}%</td>
            <td>{int(row['lookback'])}m</td>
            <td>{int(row['max_wait'])} v</td>
            <td>{int(row['choch_wait'])} v</td>
            <td>{row['sl_mult']} ATR</td>
            <td>{int(row['trades'])}</td>
            <td>{row['win_rate']:.1f}%</td>
            <td style="color: {pf_color}; font-weight: bold;">{row['pf']:.2f}</td>
            <td style="color: {ret_color};">{row['return_pct']:+.2f}%</td>
            <td style="color: {dd_color};">{row['max_dd']:.2f}%</td>
            <td><strong>{row['score']:.1f}</strong></td>
        </tr>
        """)

    table_rows_str = "".join(rows_html)

    html_content = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>Reporte de Optimización SCALP-SURFER Retesteo ({symbol})</title>
    <style>
        :root {{
            --bg: #131722;
            --panel: #1e222d;
            --card-border: #2a2e39;
            --text: #d1d4dc;
            --text-muted: #787b86;
            --accent: #2962ff;
            --green: #00e676;
            --red: #ff5252;
            --yellow: #ffeb3b;
        }}
        body {{
            background-color: var(--bg);
            color: var(--text);
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            margin: 0;
            padding: 24px;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
        }}
        .header {{
            border-bottom: 1px solid var(--card-border);
            padding-bottom: 16px;
            margin-bottom: 24px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .header h1 {{ margin: 0; font-size: 24px; color: #fff; }}
        .header .badge {{
            background: rgba(41, 98, 255, 0.15);
            color: #2962ff;
            border: 1px solid #2962ff;
            padding: 4px 12px;
            border-radius: 12px;
            font-size: 13px;
            font-weight: 600;
        }}
        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 16px;
            margin-bottom: 28px;
        }}
        .card {{
            background: var(--panel);
            border: 1px solid var(--card-border);
            border-radius: 8px;
            padding: 18px;
        }}
        .card .title {{ font-size: 12px; text-transform: uppercase; color: var(--text-muted); margin-bottom: 6px; }}
        .card .value {{ font-size: 26px; font-weight: bold; color: #fff; }}
        .card .sub {{ font-size: 12px; color: var(--text-muted); margin-top: 4px; }}
        .charts-section {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            margin-bottom: 30px;
        }}
        @media (max-width: 860px) {{
            .charts-section {{ grid-template-columns: 1fr; }}
        }}
        .chart-box {{
            background: var(--panel);
            border: 1px solid var(--card-border);
            border-radius: 8px;
            padding: 16px;
            text-align: center;
        }}
        .chart-box img {{ max-width: 100%; height: auto; border-radius: 4px; }}
        .chart-box h3 {{ margin-top: 0; font-size: 15px; color: #fff; }}
        .table-section {{
            background: var(--panel);
            border: 1px solid var(--card-border);
            border-radius: 8px;
            padding: 20px;
            overflow-x: auto;
        }}
        .table-controls {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
        }}
        .search-box {{
            background: var(--bg);
            border: 1px solid var(--card-border);
            color: #fff;
            padding: 8px 12px;
            border-radius: 6px;
            font-size: 13px;
            width: 240px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
            text-align: left;
        }}
        th, td {{
            padding: 10px 12px;
            border-bottom: 1px solid var(--card-border);
        }}
        th {{
            color: var(--text-muted);
            font-weight: 600;
            cursor: pointer;
            user-select: none;
        }}
        th:hover {{ color: #fff; }}
        tr:hover {{ background: rgba(255, 255, 255, 0.03); }}
        .footer {{
            margin-top: 30px;
            text-align: center;
            color: var(--text-muted);
            font-size: 12px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div>
                <h1>🏄 SCALP-SURFER SMC: Calibración Retesteo Post-CHoCH</h1>
                <div style="color: var(--text-muted); font-size: 13px; margin-top: 4px;">
                    Símbolo: <strong>{symbol}</strong> &bull; Total combinaciones evaluadas: <strong>{total_eval}</strong>
                </div>
            </div>
            <div class="badge">Opción B: Pullback Entry</div>
        </div>

        <div class="kpi-grid">
            <div class="card">
                <div class="title">Mejor Configuración</div>
                <div class="value" style="color: var(--green);">1:{best['rr']} | {int(best['pullback_pct']*100)}%</div>
                <div class="sub">Lookback: {int(best['lookback'])}m &bull; Wait: {int(best['max_wait'])} velas</div>
            </div>
            <div class="card">
                <div class="title">Profit Factor Óptimo</div>
                <div class="value" style="color: var(--green);">{best['pf']:.2f}</div>
                <div class="sub">Puntuación: {best['score']:.1f} pts</div>
            </div>
            <div class="card">
                <div class="title">Retorno Neto</div>
                <div class="value" style="color: var(--green);">{best['return_pct']:+.2f}%</div>
                <div class="sub">R: {best['net_r']:+.1f}R</div>
            </div>
            <div class="card">
                <div class="title">Win Rate</div>
                <div class="value">{best['win_rate']:.1f}%</div>
                <div class="sub">{int(best['trades'])} operaciones totales</div>
            </div>
            <div class="card">
                <div class="title">Max Drawdown</div>
                <div class="value" style="color: var(--green);">{best['max_dd']:.2f}%</div>
                <div class="sub">SL Buffer: {best['sl_mult']} ATR</div>
            </div>
        </div>

        <div class="charts-section">
            <div class="chart-box">
                <h3>🗺️ Mapa de Calor: % Pullback vs. Ratio R:R</h3>
                {"<img src='" + rel_heatmap + "' alt='Heatmap'>" if rel_heatmap else "<p style='color: var(--text-muted);'>Instala matplotlib para ver el gráfico</p>"}
            </div>
            <div class="chart-box">
                <h3>🎯 Frontera Riesgo vs. Retorno (Scatter Plot)</h3>
                {"<img src='" + rel_scatter + "' alt='Scatter Plot'>" if rel_scatter else "<p style='color: var(--text-muted);'>Instala matplotlib para ver el gráfico</p>"}
            </div>
        </div>

        <div class="table-section">
            <div class="table-controls">
                <h3 style="margin: 0; font-size: 16px;">Ranking Completo de Configuraciones (Retesteo)</h3>
                <input type="text" id="searchInput" class="search-box" placeholder="Filtrar (ej. 1:1.5, 50%)..." onkeyup="filterTable()">
            </div>
            <table id="resultsTable">
                <thead>
                    <tr>
                        <th onclick="sortTable(0, true)"># ⬍</th>
                        <th onclick="sortTable(1, false)">R:R ⬍</th>
                        <th onclick="sortTable(2, true)">Pullback ⬍</th>
                        <th onclick="sortTable(3, true)">Lookback ⬍</th>
                        <th onclick="sortTable(4, true)">Espera Lím ⬍</th>
                        <th onclick="sortTable(5, true)">Espera CHoCH ⬍</th>
                        <th onclick="sortTable(6, true)">SL ATR ⬍</th>
                        <th onclick="sortTable(7, true)">Trades ⬍</th>
                        <th onclick="sortTable(8, true)">Win Rate ⬍</th>
                        <th onclick="sortTable(9, true)">Profit Factor ⬍</th>
                        <th onclick="sortTable(10, true)">Retorno ⬍</th>
                        <th onclick="sortTable(11, true)">Max DD ⬍</th>
                        <th onclick="sortTable(12, true)">Score ⬍</th>
                    </tr>
                </thead>
                <tbody>
                    {table_rows_str}
                </tbody>
            </table>
        </div>

        <div class="footer">
            TRIDENT 415 & SCALP-SURFER SMC Quantitative Systems &bull; Conexión Automática a MetaTrader 5
        </div>
    </div>

    <script>
        function filterTable() {{
            var input = document.getElementById("searchInput");
            var filter = input.value.toUpperCase();
            var table = document.getElementById("resultsTable");
            var tr = table.getElementsByTagName("tr");
            for (var i = 1; i < tr.length; i++) {{
                var visible = false;
                var tds = tr[i].getElementsByTagName("td");
                for (var j = 0; j < tds.length; j++) {{
                    if (tds[j] && tds[j].innerText.toUpperCase().indexOf(filter) > -1) {{
                        visible = true;
                        break;
                    }}
                }}
                tr[i].style.display = visible ? "" : "none";
            }}
        }}

        function sortTable(n, isNumeric) {{
            var table = document.getElementById("resultsTable");
            var rows = Array.from(table.rows).slice(1);
            var ascending = table.getAttribute("data-sort-dir") !== "asc";
            table.setAttribute("data-sort-dir", ascending ? "asc" : "desc");

            rows.sort(function(rowA, rowB) {{
                var cellA = rowA.cells[n].innerText.replace(/[^0-9.-]/g, '');
                var cellB = rowB.cells[n].innerText.replace(/[^0-9.-]/g, '');
                if (isNumeric) {{
                    var valA = parseFloat(cellA) || 0;
                    var valB = parseFloat(cellB) || 0;
                    return ascending ? valA - valB : valB - valA;
                }} else {{
                    return ascending ? cellA.localeCompare(cellB) : cellB.localeCompare(cellA);
                }}
            }});

            var tbody = table.getElementsByTagName('tbody')[0];
            rows.forEach(function(row) {{ tbody.appendChild(row); }});
        }}
    </script>
</body>
</html>
"""

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    return html_path


def main():
    parser = argparse.ArgumentParser(description="Optimizador Cuantitativo Multi-Núcleo para SCALP-SURFER (Retesteo Post-CHoCH)")
    parser.add_argument("--csv", type=str, required=True, help="Ruta al CSV histórico de 1 minuto")
    parser.add_argument("--symbol", type=str, default="EUR/USD", help="Símbolo a optimizar")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial para la prueba")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo porcentual por trade (ej. 0.01 para 1 por ciento)")
    parser.add_argument("--workers", type=int, default=None, help="Número de hilos/núcleos CPU (por defecto todos)")
    parser.add_argument("--quick", action="store_true", help="Búsqueda rápida reducida (menos puntos de grid)")
    parser.add_argument("--choch-wait", type=int, default=8, help="Velas máximas para confirmar CHoCH (por defecto 8)")
    parser.add_argument("--choch-waits", type=int, nargs="+", default=None, help="Lista de valores de espera CHoCH a probar (ej. --choch-waits 8 10 12)")
    parser.add_argument("--test-choch-waits", action="store_true", help="Probar comparativa rápida de espera CHoCH en [8, 10, 12] velas")
    parser.add_argument("--no-session-filter", action="store_true", help="Desactivar filtro de sesiones Londres/NY")
    parser.add_argument("--no-1h-filter", action="store_true", help="Desactivar filtro de protección 1H")
    parser.add_argument("--no-news-filter", action="store_true", help="Desactivar filtro histórico de noticias de alto impacto (NFP, CPI)")
    parser.add_argument("--market", type=str, default="forex", choices=["forex", "metals", "us_indices", "eu_indices"], help="Mercado: forex/metals (Londres+NY), us_indices (Wall St), eu_indices (Europa)")
    parser.add_argument("--output-dir", type=str, default="reports", help="Carpeta para guardar gráficos y reportes")
    args = parser.parse_args()

    if not os.path.exists(args.csv):
        print(f"Error: No existe el archivo CSV en {args.csv}")
        sys.exit(1)

    print(f"\n" + "=" * 70)
    print(f"  OPTIMIZADOR MULTI-NÚCLEO: SCALP-SURFER SMC (RETESTEO POST-CHOCH)")
    print(f"=" * 70)
    print(f"Símbolo          : {args.symbol}")
    print(f"Datos fuente     : {args.csv}")
    print(f"Capital Inicial  : ${args.capital:,.2f}")
    print(f"Riesgo por trade : {args.risk * 100:.1f}%")
    print(f"Sesiones Londres/NY: {'No' if args.no_session_filter else 'Sí'}")
    print(f"Mercado Objetivo : {args.market.upper()}")
    print(f"Filtro Macro 1H  : {'No' if args.no_1h_filter else 'Sí'}")
    print(f"Filtro Noticias  : {'No' if args.no_news_filter else 'Sí (Protección NFP / CPI)'}")
    print("=" * 70)

    # 1. Cargar y pre-calcular indicadores multi-temporal (1H, 15M, 1M)
    print("\n[1/3] Cargando datos y pre-calculando indicadores multi-temporal (1H, 15M, 1M)...")
    start_load = datetime.now()
    df_1m = pd.read_csv(args.csv)
    df_1m["datetime"] = pd.to_datetime(df_1m["datetime"])
    merged_data = prepare_scalp_data(df_1m)
    dur_load = (datetime.now() - start_load).total_seconds()
    print(f"✓ Datos preparados: {len(merged_data):,} barras de 1M listas en {dur_load:.1f}s.")

    # 2. Definir Grid de Parámetros
    if args.test_choch_waits:
        # Cuadrícula comparativa enfocada en evaluar 8 vs 10 vs 12 velas de espera CHoCH (12 combinaciones)
        rr_list = [1.8, 2.0]
        pullback_list = [0.382, 0.50]
        lookback_list = [30]
        max_wait_list = [8]
        sl_mult_list = [0.3]
        cooldown_list = [20]
        choch_wait_list = [8, 10, 12]
    elif args.quick:
        # Cuadrícula rápida estándar (12 combinaciones)
        rr_list = [1.3, 1.5, 1.8, 2.0]
        pullback_list = [0.382, 0.50, 0.618]
        lookback_list = [30]
        max_wait_list = [8]
        sl_mult_list = [0.3]
        cooldown_list = [20]
        choch_wait_list = args.choch_waits if args.choch_waits else [args.choch_wait]
    else:
        # Cuadrícula exhaustiva estándar
        rr_list = [1.3, 1.5, 1.8, 2.0]
        pullback_list = [0.382, 0.50, 0.618]
        lookback_list = [20, 30, 45]
        max_wait_list = [6, 8]
        sl_mult_list = [0.25, 0.35]
        cooldown_list = [20]
        choch_wait_list = args.choch_waits if args.choch_waits else [args.choch_wait]

    grid = list(itertools.product(rr_list, pullback_list, lookback_list, max_wait_list, sl_mult_list, cooldown_list, choch_wait_list))
    total_combs = len(grid)
    cpu_cores = args.workers if args.workers else (os.cpu_count() or 4)

    print(f"\n[2/3] Ejecutando simulación paralela de {total_combs} combinaciones en {cpu_cores} núcleos CPU...")
    start_sim = datetime.now()

    with multiprocessing.Pool(
        processes=cpu_cores,
        initializer=init_worker,
        initargs=(merged_data, args.symbol, args.capital, args.risk, not args.no_session_filter, not args.no_1h_filter, not args.no_news_filter, args.market)
    ) as pool:
        results = pool.map(evaluate_combination, grid)

    dur_sim = (datetime.now() - start_sim).total_seconds()
    print(f"✓ Simulación completada en {dur_sim:.1f} segundos ({total_combs / max(dur_sim, 0.001):.1f} comb/s).")

    df_results = pd.DataFrame(results)
    df_results = df_results.sort_values(by=["score", "pf", "return_pct"], ascending=False).reset_index(drop=True)

    # 3. Mostrar Tabla de Líderes (Top 10)
    print("\n" + "=" * 102)
    print(f"               TOP 10 CONFIGURACIONES ÓPTIMAS RETESTEO ({args.symbol})")
    print("=" * 102)
    print(f"{'#':<3} {'R:R':<6} {'Pullback':<10} {'Lookback':<9} {'Esp.Lím':<9} {'Esp.CH':<8} {'SL Buf':<8} {'Trades':<8} {'WinRate':<9} {'PF':<7} {'Retorno':<10} {'MaxDD':<8} {'Score':<7}")
    print("-" * 102)
    for idx in range(min(10, len(df_results))):
        row = df_results.iloc[idx]
        pb_str = f"{int(row['pullback_pct']*100)}%"
        print(f"{idx+1:<3} 1:{row['rr']:<4} {pb_str:<10} {int(row['lookback'])}m{'':<6} {int(row['max_wait'])} v{'':<5} {int(row['choch_wait'])} v{'':<4} {row['sl_mult']:<8} "
              f"{int(row['trades']):<8} {row['win_rate']:>5.1f}%   {row['pf']:>5.2f} {row['return_pct']:>+7.2f}%  {row['max_dd']:>5.2f}% {row['score']:>6.1f}")
    print("=" * 102)

    # 4. Generar Visualizaciones y Reporte HTML
    print("\n[3/3] Generando gráficos y reporte interactivo...")
    heatmap_p, scatter_p = generate_visualizations(df_results, args.symbol, args.output_dir)
    if heatmap_p:
        print(f"✓ Mapa de Calor guardado en : {heatmap_p}")
        print(f"✓ Scatter Plot guardado en  : {scatter_p}")

    html_p = generate_html_report(df_results, args.symbol, args.output_dir, heatmap_p, scatter_p)
    print(f"✓ Reporte Interactivo HTML  : {html_p}")

    # 5. Exportar Mejor Configuración a JSON
    best = df_results.iloc[0]
    sym_clean = args.symbol.replace("/", "").replace(".", "").upper()
    export_filename = f"config_scalp_retest_{sym_clean}.json"
    best_config = {
        "symbol": args.symbol,
        "clean_symbol": sym_clean,
        "strategy": "SCALP_SURFER_RETEST_PULLBACK",
        "updated_at": datetime.now().isoformat(),
        "parameters": {
            "rr_ratio": float(best["rr"]),
            "pullback_pct": float(best["pullback_pct"]),
            "lookback_swing": int(best["lookback"]),
            "max_pullback_wait": int(best["max_wait"]),
            "max_choch_wait": int(best["choch_wait"]),
            "sl_atr_mult": float(best["sl_mult"]),
            "cooldown_bars": int(best["cooldown"])
        },
        "performance": {
            "total_trades": int(best["trades"]),
            "win_rate": float(best["win_rate"]),
            "profit_factor": float(best["pf"]),
            "net_return_pct": float(best["return_pct"]),
            "max_drawdown_pct": float(best["max_dd"]),
            "score": float(best["score"])
        }
    }

    with open(export_filename, "w", encoding="utf-8") as f:
        json.dump(best_config, f, indent=4)
    print(f"✓ Mejor configuración exportada a: {export_filename}")
    print("\n¡Optimización de Retesteo finalizada con éxito!\n")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
