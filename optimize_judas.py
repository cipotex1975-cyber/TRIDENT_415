"""
OPTIMIZADOR CUANTITATIVO MULTI-NÚCLEO PARA JUDAS SWING (FRANKFURT & LONDRES OPENING SWEEP)
Ejecuta Grid Search paralelo para calibrar R:R, Target Mode (Fijo vs Asia Opuesto),
Profundidad de Barrida (min/max ATR), Colchón de SL y Modo de Entrada (Re-ingreso vs Retesteo Límite).
Genera tablas de clasificación, reportes HTML interactivos con TradingView theme
y exporta automáticamente el archivo de configuración config_judas_<SYMBOL>.json.
"""

import argparse
import csv
import datetime
import itertools
import json
import math
import multiprocessing
import os
import sys
from typing import List, Dict, Any, Tuple

from backtest_judas import (
    load_candles_csv,
    run_judas_simulation
)

# Variables globales para trabajadores
_global_candles = None
_global_symbol = None
_global_capital = None
_global_risk = None
_global_close_pre_ny = None
_global_use_news = None


def init_worker(candles, symbol, capital, risk, close_pre_ny, use_news):
    """Inicializa la memoria de velas en cada proceso trabajador."""
    global _global_candles, _global_symbol, _global_capital, _global_risk, _global_close_pre_ny, _global_use_news
    _global_candles = candles
    _global_symbol = symbol
    _global_capital = capital
    _global_risk = risk
    _global_close_pre_ny = close_pre_ny
    _global_use_news = use_news


def evaluate_combo(params):
    """Evalúa una sola combinación de parámetros sobre las velas compartidas."""
    rr, target_mode, min_sweep, max_sweep, sl_mult, entry_mode, max_wait_retest, max_asia_mult = params

    trades, final_cap = run_judas_simulation(
        _global_candles,
        symbol=_global_symbol,
        initial_capital=_global_capital,
        risk_pct=_global_risk,
        rr=rr,
        target_mode=target_mode,
        min_sweep_atr=min_sweep,
        max_sweep_atr=max_sweep,
        sl_atr_mult=sl_mult,
        entry_mode=entry_mode,
        max_wait_retest=max_wait_retest,
        max_asia_mult=max_asia_mult,
        close_at_pre_ny=_global_close_pre_ny,
        use_news_filter=_global_use_news
    )

    trades_count = len(trades)
    if trades_count == 0:
        return {
            "rr": rr,
            "target_mode": target_mode,
            "min_sweep": min_sweep,
            "max_sweep": max_sweep,
            "sl_mult": sl_mult,
            "entry_mode": entry_mode,
            "max_wait_retest": max_wait_retest,
            "max_asia_mult": max_asia_mult,
            "trades": 0,
            "win_rate": 0.0,
            "pf": 0.0,
            "net_r": 0.0,
            "return_pct": 0.0,
            "max_dd": 0.0,
            "score": -999.0
        }

    wins = sum(1 for t in trades if t["pnl_r"] > 0)
    win_rate = (wins / trades_count) * 100.0

    gross_profit = sum(t["pnl_usd"] for t in trades if t["pnl_usd"] > 0)
    gross_loss = abs(sum(t["pnl_usd"] for t in trades if t["pnl_usd"] < 0))
    pf = (gross_profit / gross_loss) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)

    net_r = sum(t["pnl_r"] for t in trades)
    ret_pct = ((final_cap - _global_capital) / _global_capital) * 100.0

    peak = _global_capital
    max_dd = 0.0
    for t in trades:
        cap = t["capital"]
        if cap > peak: peak = cap
        dd = (peak - cap) / peak * 100.0
        if dd > max_dd: max_dd = dd

    # Score ponderado
    trade_factor = math.log10(max(trades_count, 1))
    calmar_ratio = ret_pct / max(max_dd, 1.0)
    score = calmar_ratio * min(pf, 3.0) * trade_factor

    # Sharpe y Sortino Ratio
    pnl_r_list = [t["pnl_r"] for t in trades]
    if trades_count > 1:
        mean_r = sum(pnl_r_list) / trades_count
        variance = sum((r - mean_r) ** 2 for r in pnl_r_list) / (trades_count - 1)
        std_r = math.sqrt(variance)
        downside_sum_sq = sum(min(r, 0.0) ** 2 for r in pnl_r_list)
        downside_std = math.sqrt(downside_sum_sq / trades_count)
        ann_factor = math.sqrt(min(252, trades_count))
        sharpe = round((mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round((mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    return {
        "rr": rr,
        "target_mode": target_mode,
        "min_sweep": min_sweep,
        "max_sweep": max_sweep,
        "sl_mult": sl_mult,
        "entry_mode": entry_mode,
        "max_wait_retest": max_wait_retest,
        "max_asia_mult": max_asia_mult,
        "trades": trades_count,
        "win_rate": win_rate,
        "pf": pf,
        "net_r": net_r,
        "return_pct": ret_pct,
        "max_dd": max_dd,
        "sharpe": sharpe,
        "sortino": sortino,
        "score": score
    }


def generate_html_report(results: List[Dict[str, Any]], symbol: str, output_dir: str) -> str:
    """Genera reporte interactivo HTML con estilos profesionales y tabla ordenable."""
    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "").replace(".", "").upper()
    html_path = os.path.join(output_dir, f"report_judas_{sym_clean}.html")

    best = results[0]
    total_eval = len(results)

    rows_html = []
    for idx, row in enumerate(results):
        rank = idx + 1
        is_top = 'style="background: rgba(0, 230, 118, 0.12); font-weight: bold;"' if rank == 1 else ""
        pf_color = "#00e676" if row["pf"] >= 1.15 else ("#ffeb3b" if row["pf"] >= 1.0 else "#ff5252")
        ret_color = "#00e676" if row["return_pct"] > 0 else "#ff5252"
        dd_color = "#00e676" if row["max_dd"] < 12 else ("#ffeb3b" if row["max_dd"] < 20 else "#ff5252")

        target_lbl = f"1:{row['rr']}" if row["target_mode"] == "rr" else "Asia Opp"
        entry_lbl = "Re-entry" if row["entry_mode"] == "reentry" else f"Retest ({int(row['max_wait_retest'])}v)"

        rows_html.append(f"""
        <tr {is_top}>
            <td>{rank}</td>
            <td><strong>{target_lbl}</strong></td>
            <td>{entry_lbl}</td>
            <td>{row['min_sweep']} / {row['max_sweep']}</td>
            <td>{row['sl_mult']} ATR</td>
            <td>{row['max_asia_mult']}x</td>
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
    <title>Reporte de Optimización Judas Swing ({symbol})</title>
    <style>
        :root {{
            --bg: #131722;
            --panel: #1e222d;
            --card-border: #2a2e39;
            --text: #d1d4dc;
            --text-muted: #787b86;
            --accent: #00e676;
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
        .header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--card-border);
            padding-bottom: 16px;
            margin-bottom: 24px;
        }}
        .header h1 {{ margin: 0; font-size: 24px; color: #fff; }}
        .badge {{
            background: #2a2e39;
            padding: 6px 14px;
            border-radius: 4px;
            font-size: 13px;
            color: var(--accent);
            font-weight: bold;
        }}
        .grid-cards {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 16px;
            margin-bottom: 24px;
        }}
        .card {{
            background: var(--panel);
            border: 1px solid var(--card-border);
            border-radius: 8px;
            padding: 16px;
        }}
        .card .title {{ font-size: 12px; color: var(--text-muted); text-transform: uppercase; margin-bottom: 6px; }}
        .card .value {{ font-size: 22px; font-weight: bold; color: #fff; }}
        table {{
            width: 100%;
            border-collapse: collapse;
            background: var(--panel);
            border-radius: 8px;
            overflow: hidden;
            border: 1px solid var(--card-border);
            font-size: 13px;
        }}
        th, td {{
            padding: 10px 14px;
            text-align: right;
            border-bottom: 1px solid var(--card-border);
        }}
        th:first-child, td:first-child, th:nth-child(2), td:nth-child(2), th:nth-child(3), td:nth-child(3) {{
            text-align: left;
        }}
        th {{
            background: #181c27;
            color: var(--text-muted);
            cursor: pointer;
            user-select: none;
        }}
        th:hover {{ color: #fff; }}
        tr:hover {{ background: rgba(255,255,255,0.03); }}
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>Reporte Cuantitativo: Judas Swing ({symbol})</h1>
            <p style="margin: 4px 0 0 0; color: var(--text-muted); font-size: 13px;">
                Apertura Europea (Frankfurt / Londres) | Barrida de Rango Asiático (18:00 - 01:00 GMT-6)
            </p>
        </div>
        <div class="badge">Combinaciones Evaluadas: {total_eval}</div>
    </div>

    <div class="grid-cards">
        <div class="card">
            <div class="title">Configuración Ganadora</div>
            <div class="value" style="color: var(--accent); font-size: 18px;">
                {'1:' + str(best['rr']) if best['target_mode']=='rr' else 'Asia Opp'} | {best['entry_mode'].upper()}
            </div>
            <div style="font-size: 12px; color: var(--text-muted); margin-top: 4px;">
                SL: {best['sl_mult']} ATR | Sweep: {best['min_sweep']}-{best['max_sweep']}
            </div>
        </div>
        <div class="card">
            <div class="title">Profit Factor</div>
            <div class="value" style="color: {'#00e676' if best['pf']>=1.15 else '#ffeb3b'};">{best['pf']:.2f}</div>
        </div>
        <div class="card">
            <div class="title">Retorno Total</div>
            <div class="value" style="color: {'#00e676' if best['return_pct']>0 else '#ff5252'};">{best['return_pct']:+.2f}%</div>
        </div>
        <div class="card">
            <div class="title">Max Drawdown</div>
            <div class="value" style="color: {'#00e676' if best['max_dd']<12 else '#ffeb3b'};">{best['max_dd']:.2f}%</div>
        </div>
        <div class="card">
            <div class="title">Win Rate / Trades</div>
            <div class="value">{best['win_rate']:.1f}% <span style="font-size: 14px; color: var(--text-muted);">({int(best['trades'])} ops)</span></div>
        </div>
    </div>

    <h2 style="font-size: 18px; margin-bottom: 12px;">Tabla Clasificatoria de Parámetros (Ordenable por columna)</h2>
    <table id="leaderboard">
        <thead>
            <tr>
                <th onclick="sortTable(0)">#</th>
                <th onclick="sortTable(1)">Target</th>
                <th onclick="sortTable(2)">Entrada</th>
                <th onclick="sortTable(3)">Barrida (Min/Max)</th>
                <th onclick="sortTable(4)">Colchón SL</th>
                <th onclick="sortTable(5)">Max Asia</th>
                <th onclick="sortTable(6)">Trades</th>
                <th onclick="sortTable(7)">Win Rate</th>
                <th onclick="sortTable(8)">PF</th>
                <th onclick="sortTable(9)">Retorno</th>
                <th onclick="sortTable(10)">Max DD</th>
                <th onclick="sortTable(11)">Score</th>
            </tr>
        </thead>
        <tbody>
            {table_rows_str}
        </tbody>
    </table>

    <script>
        function sortTable(n) {{
            var table = document.getElementById("leaderboard");
            var rows = Array.from(table.rows).slice(1);
            var isAsc = table.getAttribute("data-sort-dir") !== "asc";
            table.setAttribute("data-sort-dir", isAsc ? "asc" : "desc");

            rows.sort(function(rowA, rowB) {{
                var cellA = rowA.cells[n].innerText.replace(/[^0-9.-]/g, '');
                var cellB = rowB.cells[n].innerText.replace(/[^0-9.-]/g, '');
                var valA = parseFloat(cellA);
                var valB = parseFloat(cellB);
                if (isNaN(valA) || isNaN(valB)) {{
                    valA = rowA.cells[n].innerText.toLowerCase();
                    valB = rowB.cells[n].innerText.toLowerCase();
                    return isAsc ? (valA > valB ? 1 : -1) : (valA < valB ? 1 : -1);
                }}
                return isAsc ? valA - valB : valB - valA;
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
    parser = argparse.ArgumentParser(description="Optimizador Cuantitativo Multi-Núcleo para JUDAS SWING")
    parser.add_argument("--csv", type=str, required=True, help="Ruta al CSV histórico de 1 minuto")
    parser.add_argument("--symbol", type=str, default="DEU40", help="Símbolo a optimizar")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial para la prueba")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo porcentual por trade (ej. 0.01 para 1 por ciento)")
    parser.add_argument("--workers", type=int, default=None, help="Número de núcleos CPU (por defecto todos)")
    parser.add_argument("--quick", action="store_true", help="Búsqueda rápida reducida (menos combinaciones)")
    parser.add_argument("--no-news-filter", action="store_true", help="Desactivar filtro de noticias")
    parser.add_argument("--no-pre-ny-close", action="store_true", help="Desactivar salida automática a las 06:00 GMT-6")
    parser.add_argument("--output-dir", type=str, default="reports", help="Carpeta de reportes y gráficos")
    args = parser.parse_args()

    if not os.path.exists(args.csv):
        print(f"Error: El archivo CSV '{args.csv}' no existe.")
        sys.exit(1)

    print("=" * 80)
    print(f"   OPTIMIZADOR JUDAS SWING MULTI-NÚCLEO — {args.symbol}")
    print("=" * 80)

    # 1. Cargar datos
    print(f"\n[1/3] Cargando historial M1 desde: {args.csv}...")
    candles = load_candles_csv(args.csv)
    if not candles:
        print("Error: El archivo CSV está vacío o no contiene filas válidas.")
        sys.exit(1)
    print(f"✓ Cargadas {len(candles):,} velas M1.")

    # 2. Espacio de parámetros (Grid)
    if args.quick:
        rr_list = [1.8, 2.0, 2.5]
        target_mode_list = ["rr", "asia_opposite"]
        min_sweep_list = [0.5]
        max_sweep_list = [1.2]
        sl_mult_list = [0.3]
        entry_mode_list = ["reentry", "retest"]
        max_wait_retest_list = [5]
        max_asia_mult_list = [2.0]
    else:
        rr_list = [1.5, 1.8, 2.0, 2.5, 3.0]
        target_mode_list = ["rr", "asia_opposite"]
        min_sweep_list = [0.3, 0.5, 0.8]
        max_sweep_list = [1.0, 1.2, 1.5]
        sl_mult_list = [0.2, 0.3, 0.5]
        entry_mode_list = ["reentry", "retest"]
        max_wait_retest_list = [3, 5, 8]
        max_asia_mult_list = [1.5, 2.0]

    all_combos = list(itertools.product(
        rr_list,
        target_mode_list,
        min_sweep_list,
        max_sweep_list,
        sl_mult_list,
        entry_mode_list,
        max_wait_retest_list,
        max_asia_mult_list
    ))

    # Limpiar combinaciones redundantes cuando entry_mode == 'reentry'
    unique_combos = []
    seen = set()
    for c in all_combos:
        if c[5] == "reentry":
            key = (c[0], c[1], c[2], c[3], c[4], c[5], 0, c[7])
        else:
            key = c
        if key not in seen:
            seen.add(key)
            unique_combos.append(c)

    total_tasks = len(unique_combos)
    cpu_count = args.workers or multiprocessing.cpu_count()
    print(f"[2/3] Espacio de búsqueda: {total_tasks} combinaciones únicas distribuidas en {cpu_count} núcleos CPU...")

    # Ejecutar en paralelo
    with multiprocessing.Pool(
        processes=cpu_count,
        initializer=init_worker,
        initargs=(
            candles,
            args.symbol,
            args.capital,
            args.risk,
            not args.no_pre_ny_close,
            not args.no_news_filter
        )
    ) as pool:
        raw_results = pool.map(evaluate_combo, unique_combos)

    valid_results = [r for r in raw_results if r["trades"] >= 15]
    if not valid_results:
        print("\n[Aviso] Ninguna combinación generó al menos 15 operaciones válidas.")
        sys.exit(0)

    # Ordenar por Score
    valid_results.sort(key=lambda x: x["score"], reverse=True)

    # 3. Mostrar Top 10
    print("\n" + "=" * 120)
    print(f"   TOP 10 MEJORES CONFIGURACIONES JUDAS SWING ({args.symbol})")
    print("=" * 120)
    print(f"{'#':<3} {'Target':<10} {'Entrada':<12} {'Sweep Min/Max':<15} {'SL Buffer':<10} {'Trades':<8} {'WR':<8} {'PF':<7} {'Sharpe':<8} {'Sortino':<8} {'Retorno':<10} {'MaxDD':<8} {'Score':<7}")
    print("-" * 120)

    for idx in range(min(10, len(valid_results))):
        row = valid_results[idx]
        target_str = f"1:{row['rr']}" if row['target_mode'] == 'rr' else 'Asia Opp'
        entry_str = "Re-entry" if row['entry_mode'] == 'reentry' else f"Retest {int(row['max_wait_retest'])}v"
        sweep_str = f"{row['min_sweep']} / {row['max_sweep']}"
        sl_str = f"{row['sl_mult']} ATR"
        print(f"{idx+1:<3} {target_str:<10} {entry_str:<12} {sweep_str:<15} {sl_str:<10} "
              f"{int(row['trades']):<8} {row['win_rate']:>5.1f}%   {row['pf']:>5.2f} "
              f"{row.get('sharpe', 0.0):>6.2f}  {row.get('sortino', 0.0):>6.2f}   "
              f"{row['return_pct']:>+7.2f}%  "
              f"{row['max_dd']:>5.2f}% {row['score']:>6.1f}")
    print("=" * 120)

    # 4. Generar Reporte HTML
    print("\n[3/3] Generando reporte interactivo HTML...")
    html_p = generate_html_report(valid_results, args.symbol, args.output_dir)
    print(f"✓ Reporte Interactivo HTML generado: {html_p}")

    # 5. Exportar Mejor Configuración a JSON
    best = valid_results[0]
    sym_clean = args.symbol.replace("/", "").replace(".", "").upper()
    export_filename = f"config_judas_{sym_clean}.json"

    best_config = {
        "symbol": args.symbol,
        "clean_symbol": sym_clean,
        "strategy": "JUDAS_SWING_FRANKFURT_LONDON",
        "updated_at": datetime.datetime.now().isoformat(),
        "parameters": {
            "rr_ratio": float(best["rr"]),
            "target_mode": str(best["target_mode"]),
            "min_sweep_atr": float(best["min_sweep"]),
            "max_sweep_atr": float(best["max_sweep"]),
            "sl_atr_mult": float(best["sl_mult"]),
            "entry_mode": str(best["entry_mode"]),
            "max_wait_retest": int(best["max_wait_retest"]),
            "max_asia_range_mult": float(best["max_asia_mult"]),
            "session_hours_gmt6": {
                "asia_range": "18:00 - 01:00",
                "judas_window": "01:00 - 03:30",
                "pre_ny_close": "06:00"
            }
        },
        "performance": {
            "trades": int(best["trades"]),
            "win_rate": float(best["win_rate"]),
            "profit_factor": float(best["pf"]),
            "return_pct": float(best["return_pct"]),
            "max_drawdown": float(best["max_dd"]),
            "score": float(best["score"])
        }
    }

    with open(export_filename, "w", encoding="utf-8") as f:
        json.dump(best_config, f, indent=4)
    print(f"✓ Mejor configuración exportada a   : {export_filename}\n")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
