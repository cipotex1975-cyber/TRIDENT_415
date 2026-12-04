"""
OPTIMIZADOR CUANTITATIVO MULTI-NÚCLEO PARA SCALP-SURFER SMC
Ejecuta Grid Search paralelo para encontrar los parámetros óptimos (R:R, Lookback Swing, CHoCH Wait, SL ATR Buffer).
Genera tablas de líderes, mapas de calor (heatmaps), curvas de dispersión riesgo-retorno y exporta best_params.json.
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

from backtest_scalp import prepare_scalp_data, run_scalp_backtest

# Variables globales de trabajador para evitar serializar el DataFrame en cada tarea
_global_merged = None
_global_symbol = None
_global_capital = None
_global_risk = None
_global_use_session = None
_global_use_1h = None


def init_worker(merged_df, symbol, capital, risk, use_session, use_1h):
    """Inicializa la memoria compartida de cada proceso trabajador."""
    global _global_merged, _global_symbol, _global_capital, _global_risk, _global_use_session, _global_use_1h
    _global_merged = merged_df
    _global_symbol = symbol
    _global_capital = capital
    _global_risk = risk
    _global_use_session = use_session
    _global_use_1h = use_1h


def evaluate_combination(params):
    """Evalúa una sola combinación de parámetros sobre los datos pre-calculados."""
    rr, lookback, choch_wait, sl_mult, cooldown = params

    df_trades, final_cap = run_scalp_backtest(
        _global_merged,
        symbol=_global_symbol,
        initial_capital=_global_capital,
        risk_pct=_global_risk,
        rr=rr,
        lookback_swing=lookback,
        max_choch_wait=choch_wait,
        sl_atr_mult=sl_mult,
        cooldown_bars=cooldown,
        use_session_filter=_global_use_session,
        use_1h_filter=_global_use_1h,
    )

    total_trades = len(df_trades)
    if total_trades == 0:
        return {
            "rr": rr,
            "lookback": lookback,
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

    # Max Drawdown
    peak = _global_capital
    max_dd = 0.0
    for _, t in df_trades.iterrows():
        cap = t["capital"]
        peak = max(peak, cap)
        dd = (peak - cap) / peak * 100.0
        max_dd = max(max_dd, dd)

    calmar = (return_pct / max_dd) if max_dd > 0 else 0.0

    # Puntuación compuesta: premia PF y Retorno, penaliza Drawdown y castiga muestras pequeñas (< 30 trades)
    if total_trades < 30:
        penalty = 0.5
    else:
        penalty = 1.0

    score = (profit_factor * 10.0 + return_pct - (max_dd * 0.5)) * penalty

    return {
        "rr": rr,
        "lookback": lookback,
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
        "score": round(score, 2),
    }


def generate_visualizations(df_results: pd.DataFrame, symbol: str, output_dir: str):
    """Genera gráficos de mapa de calor y análisis riesgo/retorno."""
    if not HAS_MATPLOTLIB:
        print("[!] Nota: matplotlib no está instalado en este entorno de Python.")
        print("    Para habilitar gráficos e imágenes de heatmaps, ejecuta: pip install matplotlib")
        return None, None

    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "_").replace(".", "_")

    # 1. Mapa de Calor: R:R vs Lookback (Promedio de Profit Factor)
    pivot_pf = df_results.pivot_table(
        index="lookback", columns="rr", values="pf", aggfunc="mean"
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
    ax.set_yticklabels([f"{idx}m" for idx in pivot_pf.index], color="#b2b5be")

    # Anotar valores en cada celda
    for i in range(len(pivot_pf.index)):
        for j in range(len(pivot_pf.columns)):
            val = pivot_pf.values[i, j]
            if not np.isnan(val):
                ax.text(j, i, f"{val:.2f}", ha="center", va="center",
                        color="white" if val < (pivot_pf.values.max() * 0.75) else "black",
                        fontweight="bold", fontsize=9)

    ax.set_title(f"Sensibilidad SCALP-SURFER ({symbol})\nMapa de Calor: Lookback Swing vs. Ratio R:R (Profit Factor)",
                 color="white", fontweight="bold", fontsize=11, pad=12)
    ax.set_xlabel("Ratio Riesgo : Beneficio (R:R)", color="#b2b5be", fontsize=9)
    ax.set_ylabel("Ventana de Barrida (Lookback Swing)", color="#b2b5be", fontsize=9)
    plt.tight_layout()

    heatmap_path = os.path.join(output_dir, f"heatmap_scalp_{sym_clean}.png")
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
        s=df_results["trades"] * 0.25,
        alpha=0.75,
        edgecolors="#2a2e39"
    )
    cbar2 = fig2.colorbar(scatter, ax=ax2)
    cbar2.ax.yaxis.set_tick_params(color="#b2b5be")
    plt.setp(plt.getp(cbar2.ax.axes, 'yticklabels'), color='#b2b5be')
    cbar2.set_label("Profit Factor", color="white", fontsize=9)

    # Marcar el mejor punto según Score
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

    ax2.set_title(f"Frontera Riesgo vs. Retorno ({symbol})\nTamaño = Cantidad de Operaciones",
                  color="white", fontweight="bold", fontsize=11)
    ax2.set_xlabel("Max Drawdown (%)", color="#b2b5be", fontsize=9)
    ax2.set_ylabel("Retorno Total (%)", color="#b2b5be", fontsize=9)
    ax2.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
    ax2.tick_params(colors="#b2b5be", labelsize=8)
    for spine in ax2.spines.values():
        spine.set_color("#363a45")
    ax2.legend(loc="upper left", facecolor="#1e222d", edgecolor="#363a45", labelcolor="white")
    plt.tight_layout()

    scatter_path = os.path.join(output_dir, f"scatter_risk_return_{sym_clean}.png")
    fig2.savefig(scatter_path, facecolor=fig2.get_facecolor())
    plt.close(fig2)

    return heatmap_path, scatter_path


def generate_html_report(df_results: pd.DataFrame, symbol: str, output_dir: str, heatmap_path: str, scatter_path: str) -> str:
    """Genera un reporte interactivo en HTML con tabla ordenable y gráficos embebidos."""
    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "_").replace(".", "_")
    html_path = os.path.join(output_dir, f"report_scalp_{sym_clean}.html")

    best = df_results.iloc[0]
    total_eval = len(df_results)

    # Nombres relativos para que los enlaces a imágenes funcionen en cualquier carpeta
    rel_heatmap = os.path.basename(heatmap_path) if heatmap_path else ""
    rel_scatter = os.path.basename(scatter_path) if scatter_path else ""

    # Generar filas de la tabla
    rows_html = []
    for idx, row in df_results.iterrows():
        rank = idx + 1
        is_top = 'style="background: rgba(0, 230, 118, 0.12); font-weight: bold;"' if rank == 1 else ""
        pf_color = "#00e676" if row["pf"] >= 1.05 else ("#ffeb3b" if row["pf"] >= 1.0 else "#ff5252")
        ret_color = "#00e676" if row["return_pct"] > 0 else "#ff5252"
        dd_color = "#00e676" if row["max_dd"] < 10 else ("#ffeb3b" if row["max_dd"] < 18 else "#ff5252")

        rows_html.append(f"""
        <tr {is_top}>
            <td style="text-align: center;">{rank}</td>
            <td style="text-align: center;">1:{row['rr']}</td>
            <td style="text-align: center;">{int(row['lookback'])}m</td>
            <td style="text-align: center;">{int(row['choch_wait'])} velas</td>
            <td style="text-align: center;">{row['sl_mult']} ATR</td>
            <td style="text-align: right;">{int(row['trades'])}</td>
            <td style="text-align: right;">{row['win_rate']:.1f}%</td>
            <td style="text-align: right; color: {pf_color}; font-weight: bold;">{row['pf']:.2f}</td>
            <td style="text-align: right; color: {ret_color}; font-weight: bold;">{row['return_pct']:+.2f}%</td>
            <td style="text-align: right; color: {dd_color};">{row['max_dd']:.2f}%</td>
            <td style="text-align: right;">{row['score']:.1f}</td>
        </tr>
        """)

    table_rows_str = "\n".join(rows_html)

    html_content = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Reporte de Optimización SCALP-SURFER | {symbol}</title>
    <style>
        :root {{
            --bg-dark: #0d1117;
            --card-bg: #161b22;
            --border-color: #30363d;
            --text-main: #c9d1d9;
            --text-muted: #8b949e;
            --accent: #2962ff;
            --green: #00e676;
            --red: #ff5252;
            --yellow: #ffd600;
        }}
        body {{
            background-color: var(--bg-dark);
            color: var(--text-main);
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            margin: 0;
            padding: 24px;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
        }}
        .header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 16px;
            margin-bottom: 24px;
        }}
        .header h1 {{
            margin: 0;
            font-size: 24px;
            color: #ffffff;
        }}
        .badge {{
            background: #1f6feb22;
            color: #58a6ff;
            padding: 4px 10px;
            border-radius: 12px;
            font-size: 13px;
            border: 1px solid #1f6feb55;
        }}
        .grid-cards {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 16px;
            margin-bottom: 28px;
        }}
        .card {{
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
        }}
        .card .title {{
            font-size: 12px;
            color: var(--text-muted);
            text-transform: uppercase;
            letter-spacing: 0.5px;
            margin-bottom: 6px;
        }}
        .card .value {{
            font-size: 22px;
            font-weight: bold;
            color: #ffffff;
        }}
        .card .sub {{
            font-size: 11px;
            color: var(--text-muted);
            margin-top: 4px;
        }}
        .charts-section {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            margin-bottom: 32px;
        }}
        @media (max-width: 900px) {{
            .charts-section {{
                grid-template-columns: 1fr;
            }}
        }}
        .chart-box {{
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
            text-align: center;
        }}
        .chart-box h3 {{
            margin-top: 0;
            font-size: 15px;
            color: #ffffff;
            margin-bottom: 12px;
        }}
        .chart-box img {{
            max-width: 100%;
            height: auto;
            border-radius: 6px;
            border: 1px solid var(--border-color);
        }}
        .table-section {{
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 20px;
        }}
        .table-controls {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
        }}
        .search-box {{
            background: #0d1117;
            border: 1px solid var(--border-color);
            color: white;
            padding: 8px 14px;
            border-radius: 6px;
            font-size: 13px;
            width: 260px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
        }}
        th, td {{
            padding: 10px 12px;
            border-bottom: 1px solid var(--border-color);
        }}
        th {{
            background-color: #0d1117;
            color: var(--text-muted);
            font-weight: 600;
            cursor: pointer;
            user-select: none;
        }}
        th:hover {{
            color: #ffffff;
        }}
        tr:hover td {{
            background-color: rgba(255, 255, 255, 0.03);
        }}
        .footer {{
            text-align: center;
            margin-top: 32px;
            color: var(--text-muted);
            font-size: 12px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div>
                <h1>📊 Reporte de Optimización Cuantitativa — {symbol}</h1>
                <div style="font-size: 13px; color: var(--text-muted); margin-top: 4px;">
                    Estrategia SCALP-SURFER SMC (1H -> 15M -> 1M) | {total_eval} combinaciones evaluadas
                </div>
            </div>
            <div class="badge">Generado: {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>
        </div>

        <div class="grid-cards">
            <div class="card">
                <div class="title">Configuración Ganadora</div>
                <div class="value" style="color: var(--green);">R:R 1:{best['rr']}</div>
                <div class="sub">Lookback: {int(best['lookback'])}m | CHoCH: {int(best['choch_wait'])} velas</div>
            </div>
            <div class="card">
                <div class="title">Profit Factor</div>
                <div class="value" style="color: #58a6ff;">{best['pf']:.2f}</div>
                <div class="sub">Expectativa positiva</div>
            </div>
            <div class="card">
                <div class="title">Retorno Neto</div>
                <div class="value" style="color: var(--green);">{best['return_pct']:+.2f}%</div>
                <div class="sub">En el periodo analizado</div>
            </div>
            <div class="card">
                <div class="title">Win Rate</div>
                <div class="value">{best['win_rate']:.1f}%</div>
                <div class="sub">{int(best['trades'])} operaciones totales</div>
            </div>
            <div class="card">
                <div class="title">Max Drawdown</div>
                <div class="value" style="color: var(--yellow);">{best['max_dd']:.2f}%</div>
                <div class="sub">SL Buffer: {best['sl_mult']} ATR</div>
            </div>
        </div>

        <div class="charts-section">
            <div class="chart-box">
                <h3>🗺️ Mapa de Calor: Sensibilidad R:R vs. Lookback</h3>
                {"<img src='" + rel_heatmap + "' alt='Heatmap'>" if rel_heatmap else "<p style='color: var(--text-muted);'>Instala matplotlib para ver el gráfico</p>"}
            </div>
            <div class="chart-box">
                <h3>🎯 Frontera Riesgo vs. Retorno (Scatter Plot)</h3>
                {"<img src='" + rel_scatter + "' alt='Scatter Plot'>" if rel_scatter else "<p style='color: var(--text-muted);'>Instala matplotlib para ver el gráfico</p>"}
            </div>
        </div>

        <div class="table-section">
            <div class="table-controls">
                <h3 style="margin: 0; font-size: 16px;">Ranking Completo de Configuraciones</h3>
                <input type="text" id="searchInput" class="search-box" placeholder="Filtrar (ej. 1:1.5, 30m)..." onkeyup="filterTable()">
            </div>
            <table id="resultsTable">
                <thead>
                    <tr>
                        <th onclick="sortTable(0, true)"># ⬍</th>
                        <th onclick="sortTable(1, false)">R:R ⬍</th>
                        <th onclick="sortTable(2, true)">Lookback ⬍</th>
                        <th onclick="sortTable(3, true)">CHoCH ⬍</th>
                        <th onclick="sortTable(4, true)">SL ATR ⬍</th>
                        <th onclick="sortTable(5, true)">Trades ⬍</th>
                        <th onclick="sortTable(6, true)">Win Rate ⬍</th>
                        <th onclick="sortTable(7, true)">Profit Factor ⬍</th>
                        <th onclick="sortTable(8, true)">Retorno ⬍</th>
                        <th onclick="sortTable(9, true)">Max DD ⬍</th>
                        <th onclick="sortTable(10, true)">Score ⬍</th>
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
    parser = argparse.ArgumentParser(description="Optimizador Cuantitativo Multi-Núcleo para SCALP-SURFER")
    parser.add_argument("--csv", type=str, required=True, help="Ruta al CSV histórico de 1 minuto")
    parser.add_argument("--symbol", type=str, default="EUR/USD", help="Símbolo a optimizar")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial para la prueba")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo porcentual por trade (ej. 0.01 para 1 por ciento)")
    parser.add_argument("--workers", type=int, default=None, help="Número de hilos/núcleos CPU (por defecto todos)")
    parser.add_argument("--quick", action="store_true", help="Búsqueda rápida reducida (menos puntos de grid)")
    parser.add_argument("--no-session-filter", action="store_true", help="Desactivar filtro de sesiones Londres/NY")
    parser.add_argument("--no-1h-filter", action="store_true", help="Desactivar filtro de protección 1H")
    parser.add_argument("--output-dir", type=str, default="reports", help="Carpeta para guardar gráficos y reportes")
    args = parser.parse_args()

    if not os.path.exists(args.csv):
        print(f"Error: No existe el archivo CSV en {args.csv}")
        sys.exit(1)

    print(f"\n" + "=" * 65)
    print(f"  OPTIMIZADOR CUANTITATIVO MULTI-NÚCLEO: SCALP-SURFER SMC")
    print(f"=" * 65)
    print(f"Símbolo          : {args.symbol}")
    print(f"Datos fuente     : {args.csv}")
    print(f"Capital Inicial  : ${args.capital:,.2f}")
    print(f"Riesgo por trade : {args.risk * 100:.1f}%")
    print(f"Sesiones Londres/NY: {'No' if args.no_session_filter else 'Sí'}")
    print(f"Filtro Macro 1H  : {'No' if args.no_1h_filter else 'Sí'}")
    print("=" * 65)

    # 1. Cargar y preparar datos 1M vectorizados (1 sola vez para todo el grid)
    print("\n[1/3] Cargando datos y pre-calculando indicadores multi-temporal (1H, 15M, 1M)...")
    start_load = datetime.now()
    df_1m = pd.read_csv(args.csv)
    df_1m["datetime"] = pd.to_datetime(df_1m["datetime"])
    merged_data = prepare_scalp_data(df_1m)
    dur_load = (datetime.now() - start_load).total_seconds()
    print(f"✓ Datos preparados: {len(merged_data):,} barras de 1M listas en {dur_load:.1f}s.")

    # 2. Definir Grid de Parámetros
    if args.quick:
        # Cuadrícula rápida (16 combinaciones)
        rr_list = [1.3, 1.5, 1.8, 2.0]
        lookback_list = [20, 30]
        choch_list = [8]
        sl_mult_list = [0.3]
        cooldown_list = [20]
    else:
        # Cuadrícula estándar exhaustiva (54 combinaciones)
        rr_list = [1.3, 1.5, 1.8, 2.0]
        lookback_list = [20, 30, 45]
        choch_list = [6, 8, 12]
        sl_mult_list = [0.25, 0.35]
        cooldown_list = [20]

    grid = list(itertools.product(rr_list, lookback_list, choch_list, sl_mult_list, cooldown_list))
    total_combs = len(grid)
    cpu_cores = args.workers if args.workers else (os.cpu_count() or 4)

    print(f"\n[2/3] Ejecutando simulación paralela de {total_combs} combinaciones en {cpu_cores} núcleos CPU...")
    start_sim = datetime.now()

    with multiprocessing.Pool(
        processes=cpu_cores,
        initializer=init_worker,
        initargs=(merged_data, args.symbol, args.capital, args.risk, not args.no_session_filter, not args.no_1h_filter)
    ) as pool:
        results = pool.map(evaluate_combination, grid)

    dur_sim = (datetime.now() - start_sim).total_seconds()
    print(f"✓ Simulación completada en {dur_sim:.1f} segundos ({total_combs / max(dur_sim, 0.001):.1f} comb/s).")

    df_results = pd.DataFrame(results)
    df_results = df_results.sort_values(by=["score", "pf", "return_pct"], ascending=False).reset_index(drop=True)

    # 3. Mostrar Tabla de Líderes (Top 10)
    print("\n" + "=" * 88)
    print(f"                   TOP 10 CONFIGURACIONES ÓPTIMAS ({args.symbol})")
    print("=" * 88)
    print(f"{'#':<3} {'R:R':<6} {'Lookback':<9} {'CHoCH':<7} {'SL Buf':<8} {'Trades':<8} {'WinRate':<9} {'PF':<7} {'Retorno':<10} {'MaxDD':<8} {'Score':<7}")
    print("-" * 88)
    for idx in range(min(10, len(df_results))):
        row = df_results.iloc[idx]
        print(f"{idx+1:<3} 1:{row['rr']:<4} {int(row['lookback'])}m{'':<6} {int(row['choch_wait'])}{'':<5} {row['sl_mult']:<8} "
              f"{int(row['trades']):<8} {row['win_rate']:>5.1f}%   {row['pf']:>5.2f} {row['return_pct']:>+7.2f}%  {row['max_dd']:>5.2f}% {row['score']:>6.1f}")
    print("=" * 88)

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
    export_filename = f"config_scalp_{sym_clean}.json"
    best_config = {
        "symbol": args.symbol,
        "clean_symbol": sym_clean,
        "updated_at": datetime.now().isoformat(),
        "parameters": {
            "rr_ratio": float(best["rr"]),
            "lookback_swing": int(best["lookback"]),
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
    print("\n¡Optimización finalizada con éxito!\n")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
