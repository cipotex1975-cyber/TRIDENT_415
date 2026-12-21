"""
bot_logger.py — Sistema Centralizado de Logging Dual y Auditoría Estructurada de Trades
Diseñado para TRIDENT 415 y SCALP-SURFER Retesteo.

Características:
1. Logging Dual: Salida simultánea en pantalla (consola) y en archivo diario logs/<bot_name>_YYYY-MM-DD.log.
2. Captura Global (TeeStdout): Redirige automáticamente todos los prints existentes al archivo de log sin romper la consola.
3. Auditoría Estructurada en CSV (TradeAuditor): Registra en logs/<bot_name>_trades.csv cada ciclo de vida de una orden:
   SIGNAL_SWEEP, SIGNAL_CHOCH, ORDER_PENDING, ORDER_FILLED, ORDER_CANCELLED, ORDER_BLOCKED, TRADE_CLOSED.
"""

import csv
import io
import logging
import os
import sys
import threading
from datetime import datetime, timezone, timedelta
from typing import Optional

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))


class TeeStdout:
    """Duplica cualquier escritura a sys.stdout hacia la consola y hacia el archivo de log."""
    def __init__(self, console_stream, log_file_path: str):
        self.console = console_stream
        self.log_file_path = log_file_path
        self._lock = threading.Lock()

    def write(self, message):
        # Escribir en la consola original
        self.console.write(message)
        self.console.flush()

        # Escribir en el archivo de log con codificación segura
        if message and message != "\n":
            now_str = datetime.now(EL_SALVADOR_TZ).strftime("%Y-%m-%d %H:%M:%S")
            clean_msg = message.rstrip("\r\n")
            # Si el mensaje ya tiene timestamp, no duplicarlo
            if not clean_msg.startswith("[202") and not clean_msg.startswith("[19"):
                log_line = f"[{now_str}] {clean_msg}\n"
            else:
                log_line = f"{clean_msg}\n"
        else:
            log_line = message

        with self._lock:
            try:
                with open(self.log_file_path, "a", encoding="utf-8", errors="replace") as f:
                    f.write(log_line)
            except Exception:
                pass

    def flush(self):
        self.console.flush()


class TradeAuditor:
    """Registra eventos de trading estructurados en un archivo CSV para auditoría y análisis."""
    HEADERS = [
        "timestamp",
        "symbol",
        "magic",
        "event_type",
        "ticket",
        "order_type",
        "price",
        "sl",
        "tp",
        "lots",
        "risk_dist",
        "rr_ratio",
        "macro_trend",
        "spread",
        "pnl",
        "reason",
        "details"
    ]

    def __init__(self, bot_name: str, logs_dir: str = "logs"):
        self.bot_name = bot_name
        self.logs_dir = logs_dir
        os.makedirs(self.logs_dir, exist_ok=True)
        self.csv_path = os.path.join(self.logs_dir, f"{bot_name}_trades.csv")
        self._lock = threading.Lock()
        self._init_csv()

    def _init_csv(self):
        if not os.path.exists(self.csv_path) or os.path.getsize(self.csv_path) == 0:
            with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.HEADERS)

    def record_event(
        self,
        symbol: str,
        event_type: str,
        ticket: int = 0,
        order_type: str = "",
        price: float = 0.0,
        sl: float = 0.0,
        tp: float = 0.0,
        lots: float = 0.0,
        risk_dist: float = 0.0,
        spread: int = 0,
        pnl: float = 0.0,
        reason: str = "",
        magic: int = 0,
        rr_ratio: float = 0.0,
        macro_trend: str = "",
        details: str = "",
    ):
        """
        Registra una fila en el CSV de auditoría.
        event_type puede ser:
        - SIGNAL_SWEEP (barrida de liquidez detectada)
        - SIGNAL_CHOCH (quiebre estructural y cálculo de retesteo)
        - ORDER_PENDING (orden límite enviada al broker)
        - ORDER_FILLED (orden pendiente activada a mercado)
        - ORDER_CANCELLED (cancelación por timeout o invalidación)
        - ORDER_BLOCKED (bloqueada por filtro de noticias o spread)
        - ORDER_BLOCKED_MACRO (bloqueada por filtro de tendencia macro)
        - TRADE_CLOSED (cierre de operación por TP/SL con resultado)
        """
        now_str = datetime.now(EL_SALVADOR_TZ).strftime("%Y-%m-%d %H:%M:%S")
        row = [
            now_str,
            symbol,
            magic,
            event_type,
            ticket,
            order_type,
            f"{price:.5f}" if price else "",
            f"{sl:.5f}" if sl else "",
            f"{tp:.5f}" if tp else "",
            f"{lots:.2f}" if lots else "",
            f"{risk_dist:.5f}" if risk_dist else "",
            f"1:{rr_ratio:.2f}" if rr_ratio else "",
            macro_trend,
            spread if spread else "",
            f"{pnl:.2f}" if pnl else "",
            reason.replace(",", ";"),  # Evitar romper CSV
            details.replace(",", ";")
        ]

        with self._lock:
            try:
                with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(row)
            except Exception as e:
                print(f"[Auditor Error] Escribiendo en {self.csv_path}: {e}")


class BotLogger:
    """
    Inicializa el sistema de logging dual y el auditor de trades.
    """
    def __init__(self, bot_name: str, logs_dir: str = "logs", enable_tee: bool = True):
        self.bot_name = bot_name
        self.logs_dir = logs_dir
        os.makedirs(self.logs_dir, exist_ok=True)

        # Archivo diario de log
        today_str = datetime.now(EL_SALVADOR_TZ).strftime("%Y-%m-%d")
        self.log_file = os.path.join(self.logs_dir, f"{bot_name}_{today_str}.log")

        # Auditor estructurado en CSV
        self.auditor = TradeAuditor(bot_name, logs_dir=self.logs_dir)

        # Captura automática de prints de consola
        self.tee = None
        if enable_tee:
            self.tee = TeeStdout(sys.stdout, self.log_file)
            sys.stdout = self.tee

        print(f"[Logger] ✓ Sistema de logging activo: Archivo Diario -> {self.log_file} | Auditoría -> {self.auditor.csv_path}")

    def info(self, message: str):
        """Imprime con formato de información."""
        print(f"[Info] {message}")

    def warning(self, message: str):
        """Imprime con formato de advertencia."""
        print(f"[Warning] ⚠️ {message}")

    def error(self, message: str):
        """Imprime con formato de error."""
        print(f"[Error] ✕ {message}")

    def critical(self, message: str):
        """Imprime con formato crítico."""
        print(f"[Critical] 🛑 {message}")

    def log(self, category: str, message: str):
        """Imprime con categoría formateada."""
        print(f"[{category.upper()}] {message}")

    def trade_event(
        self,
        symbol: str,
        event_type: str,
        ticket: int = 0,
        order_type: str = "",
        price: float = 0.0,
        sl: float = 0.0,
        tp: float = 0.0,
        lots: float = 0.0,
        risk_dist: float = 0.0,
        spread: int = 0,
        pnl: float = 0.0,
        reason: str = "",
        magic: int = 0,
        rr_ratio: float = 0.0,
        macro_trend: str = "",
        details: str = "",
    ):
        """Registra el evento tanto en consola como en el archivo CSV."""
        self.auditor.record_event(
            symbol=symbol,
            event_type=event_type,
            ticket=ticket,
            order_type=order_type,
            price=price,
            sl=sl,
            tp=tp,
            lots=lots,
            risk_dist=risk_dist,
            spread=spread,
            pnl=pnl,
            reason=reason,
            magic=magic,
            rr_ratio=rr_ratio,
            macro_trend=macro_trend,
            details=details,
        )

    def log_trade(self, **kwargs):
        """Alias retrocompatible para trade_event."""
        return self.trade_event(**kwargs)
