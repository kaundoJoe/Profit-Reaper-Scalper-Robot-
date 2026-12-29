
import os
import threading
import time
from datetime import datetime, timezone

from .signals import scan_symbols
from .tickerall_client import get_client


class BotRunner:
    def __init__(self):
        self.thread = None
        self.running = False
        self.account_id = None
        self.symbols = []
        self.timeframe = "H1"
        self.risk_pct = float(os.getenv("DEFAULT_RISK_PCT", "0.5"))
        self.auto_trade = False
        self.last_signals = {}
        self.log = []

    def start(self, account_id, symbols, timeframe="H1", risk_pct=0.5, auto_trade=False):
        if self.running:
            return False, "Bot is already running"
        self.account_id = account_id
        self.symbols = symbols
        self.timeframe = timeframe
        self.risk_pct = float(risk_pct)
        self.auto_trade = bool(auto_trade)
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        self._add("Bot started")
        return True, "Bot started"

    def stop(self):
        self.running = False
        self._add("Bot stopped")
        return True, "Bot stopped"

    def _add(self, msg):
        self.log.insert(0, {"time": datetime.now(timezone.utc).isoformat(), "message": msg})
        self.log = self.log[:100]

    def status(self):
        return {
            "running": self.running,
            "account_id": self.account_id,
            "symbols": self.symbols,
            "timeframe": self.timeframe,
            "risk_pct": self.risk_pct,
            "auto_trade": self.auto_trade,
            "log": self.log[:20],
        }

    def _loop(self):
        while self.running:
            try:
                signals, errors = scan_symbols(self.account_id, self.symbols, self.timeframe)
                for sig in signals:
                    key = (sig["symbol"], sig["direction"])
                    if key in self.last_signals:
                        continue
                    self.last_signals[key] = datetime.now(timezone.utc)
                    self._add(f"Signal: {sig['direction']} {sig['symbol']} at {sig['entry']}")
                    if self.auto_trade and os.getenv("LIVE_TRADING", "false").lower() == "true":
                        self._place(sig)
            except Exception as e:
                self._add(f"Scan error: {e}")
            for _ in range(60):
                if not self.running:
                    break
                time.sleep(1)

    def _place(self, sig):
        try:
            client = get_client()
            volume = self._lot_size(sig)
            order = client.orders.place(
                self.account_id,
                type="limit",
                symbol=sig["symbol"],
                side=sig["direction"],
                volume=volume,
                price=sig["entry"],
                stop_loss=sig["stop_loss"],
                take_profit=sig["take_profit"],
            )
            self._add(f"Order placed: {getattr(order, 'ticket', 'unknown')} {sig['direction']} {sig['symbol']} {volume} lots")
        except Exception as e:
            self._add(f"Order error: {e}")

    def _lot_size(self, sig):
        client = get_client()
        acct = client.accounts.get(self.account_id)
        balance = float(getattr(acct, "balance", 0) or 0)
        risk_amount = balance * self.risk_pct / 100
        sl_distance = abs(float(sig["entry"]) - float(sig["stop_loss"]))
        if sl_distance <= 0 or risk_amount <= 0:
            return 0.01
        try:
            specs = client.accounts.symbol_specs(self.account_id)
            spec = specs.get(sig["symbol"]) if isinstance(specs, dict) else None
            tick_value = float(getattr(spec, "tick_value_account", 0) or getattr(spec, "tickValueAccount", 0) or 0)
            tick_size = float(getattr(spec, "tick_size", 0) or getattr(spec, "tickSize", 0) or 0)
            min_lot = float(getattr(spec, "volume_min", 0) or getattr(spec, "volumeMin", 0) or 0.01)
            max_lot = float(getattr(spec, "volume_max", 0) or getattr(spec, "volumeMax", 0) or 100)
            step = float(getattr(spec, "volume_step", 0) or getattr(spec, "volumeStep", 0) or 0.01)
            if tick_value > 0 and tick_size > 0:
                loss_per_lot = (sl_distance / tick_size) * tick_value
                lot = risk_amount / loss_per_lot
            else:
                lot = 0.01
        except Exception:
            min_lot, max_lot, step = 0.01, 100, 0.01
            lot = 0.01
        hard_cap = float(os.getenv("MAX_LOT", "1.0"))
        lot = min(lot, max_lot, hard_cap)
        lot = max(min_lot, lot)
        if step > 0:
            lot = round(lot / step) * step
        return round(lot, 4)


bot_runner = BotRunner()
