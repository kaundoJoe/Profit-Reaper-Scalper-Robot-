
import os
from typing import Any

try:
    from tickerall import Tickerall
except Exception:
    Tickerall = None


def get_client():
    if Tickerall is None:
        raise RuntimeError("tickerall is not installed. Run: pip install tickerall")
    key = os.getenv("TICKERALL_API_KEY", "").strip()
    if not key:
        raise RuntimeError("TICKERALL_API_KEY is not set")
    return Tickerall(api_key=key)


def connect_session(server: str, account: int, password: str, broker: str = "mt5"):
    client = get_client()
    session = client.sessions.start(
        broker=broker,
        server=server,
        account=int(account),
        password=password,
        terminal_type="MOBILE",
    )
    return client, session


def account_snapshot(account_id: str):
    client = get_client()
    return client.accounts.get(account_id)


def symbols(account_id: str):
    client = get_client()
    return client.accounts.symbols(account_id)


def symbol_specs(account_id: str):
    client = get_client()
    return client.accounts.symbol_specs(account_id)


def candles(account_id: str, symbol: str, timeframe: str = "H1", hours: int = 500):
    client = get_client()
    bars = client.candles.get(
        account_id,
        symbol=symbol,
        hours=hours,
        timeframe=timeframe,
    )
    return normalize_bars(bars)


def _get(obj: Any, *names, default=None):
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if hasattr(obj, name):
            return getattr(obj, name)
    return default


def normalize_bars(bars):
    out = []
    for b in bars or []:
        out.append({
            "timestamp": _get(b, "timestamp", "time", "datetime"),
            "open": float(_get(b, "open", default=0)),
            "high": float(_get(b, "high", default=0)),
            "low": float(_get(b, "low", default=0)),
            "close": float(_get(b, "close", default=0)),
            "volume": float(_get(b, "tick_volume", "volume", default=0)),
            "spread": float(_get(b, "spread", default=0) or 0),
        })
    out = [b for b in out if b["close"] > 0]
    out.sort(key=lambda x: str(x["timestamp"]))
    return out
