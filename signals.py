
import math
from datetime import datetime, timedelta, timezone


def ema(values, period):
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for v in values[period:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(values, period=14):
    if len(values) <= period:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(values)):
        d = values[i] - values[i - 1]
        gains.append(max(d, 0))
        losses.append(max(-d, 0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def atr(candles, period=14):
    if len(candles) < 2:
        return 0.0
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if not trs:
        return 0.0
    return sum(trs[-period:]) / min(period, len(trs))


def swing_points(candles, left=2, right=2):
    highs, lows = [], []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        l = candles[i]["low"]
        if h == max(c["high"] for c in candles[i - left:i + right + 1]):
            highs.append((i, h))
        if l == min(c["low"] for c in candles[i - left:i + right + 1]):
            lows.append((i, l))
    return highs, lows


def find_fvg(candles, lookback=40):
    bull, bear = None, None
    start = max(2, len(candles) - lookback)
    for i in range(start, len(candles)):
        if candles[i]["low"] > candles[i - 2]["high"]:
            bull = {
                "low": candles[i - 2]["high"],
                "high": candles[i]["low"],
                "mid": (candles[i - 2]["high"] + candles[i]["low"]) / 2,
                "index": i,
            }
        if candles[i]["high"] < candles[i - 2]["low"]:
            bear = {
                "low": candles[i]["high"],
                "high": candles[i - 2]["low"],
                "mid": (candles[i]["high"] + candles[i - 2]["low"]) / 2,
                "index": i,
            }
    return bull, bear


def find_order_block(candles, bullish=True, lookback=40):
    start = max(1, len(candles) - lookback)
    for i in range(len(candles) - 1, start, -1):
        c = candles[i]
        prev = candles[i - 1]
        if bullish and c["close"] > c["open"] and prev["close"] < prev["open"]:
            return {"low": prev["low"], "high": prev["high"], "mid": (prev["low"] + prev["high"]) / 2}
        if not bullish and c["close"] < c["open"] and prev["close"] > prev["open"]:
            return {"low": prev["low"], "high": prev["high"], "mid": (prev["low"] + prev["high"]) / 2}
    return None


def tf_minutes(tf):
    return {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440, "W1": 10080, "MN1": 43200}.get(tf, 60)


def analyze(candles, symbol, timeframe="H1"):
    if len(candles) < 60:
        return None
    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    vols = [c["volume"] for c in candles]

    e20 = ema(closes, 20)
    e50 = ema(closes, 50)
    e200 = ema(closes, 200)
    if not e20 or not e50 or not e200:
        return None

    last = closes[-1]
    a = atr(candles, 14)
    r = rsi(closes, 14)
    avg_vol = sum(vols[-20:]) / 20 if len(vols) >= 20 else sum(vols) / max(1, len(vols))
    vol_ok = vols[-1] >= avg_vol * 0.9

    sh, sl = swing_points(candles[-80:])
    recent_high = max(highs[-30:])
    recent_low = min(lows[-30:])
    rng = max(recent_high - recent_low, 1e-9)
    discount = (last - recent_low) / rng

    bull_fvg, bear_fvg = find_fvg(candles, 40)
    bull_ob = find_order_block(candles, True, 40)
    bear_ob = find_order_block(candles, False, 40)

    trend_up = e20[-1] > e50[-1] > e200[-1]
    trend_down = e20[-1] < e50[-1] < e200[-1]
    bos_up = last > recent_high * 0.999
    bos_down = last < recent_low * 1.001
    sweep_low = lows[-1] < min(lows[-20:-1]) and last > min(lows[-20:-1])
    sweep_high = highs[-1] > max(highs[-20:-1]) and last < max(highs[-20:-1])

    bull_score = sum([trend_up, bos_up, sweep_low, 45 <= r <= 72, discount < 0.55, vol_ok, bull_fvg is not None])
    bear_score = sum([trend_down, bos_down, sweep_high, 28 <= r <= 55, discount > 0.45, vol_ok, bear_fvg is not None])

    direction = None
    if bull_score >= 4 and bull_score > bear_score:
        direction = "BUY"
    elif bear_score >= 4 and bear_score > bull_score:
        direction = "SELL"
    if not direction:
        return None

    if direction == "BUY":
        zone = bull_fvg["mid"] if bull_fvg else (bull_ob["mid"] if bull_ob else last - a * 0.5)
        entry = min(last, zone)
        stop = min(recent_low, entry - a * 1.2)
        risk = max(entry - stop, a * 0.6)
        tp = max(recent_high, entry + risk * 2)
        reasons = [
            "Higher-timeframe EMA structure is bullish." if trend_up else "Bullish structure is developing.",
            "Break of structure above a recent swing high." if bos_up else "Price is holding above the discount zone.",
            "Liquidity sweep below a prior low, then rejection." if sweep_low else "Demand/order-block reaction is present.",
            f"RSI is {r:.1f}, supporting momentum without being extreme.",
            f"Price is in the discount half of the recent range ({discount*100:.0f}%).",
            "Bullish fair value gap or order block is available for a retest entry.",
        ]
    else:
        zone = bear_fvg["mid"] if bear_fvg else (bear_ob["mid"] if bear_ob else last + a * 0.5)
        entry = max(last, zone)
        stop = max(recent_high, entry + a * 1.2)
        risk = max(stop - entry, a * 0.6)
        tp = min(recent_low, entry - risk * 2)
        reasons = [
            "Higher-timeframe EMA structure is bearish." if trend_down else "Bearish structure is developing.",
            "Break of structure below a recent swing low." if bos_down else "Price is rejecting the premium zone.",
            "Liquidity sweep above a prior high, then rejection." if sweep_high else "Supply/order-block rejection is present.",
            f"RSI is {r:.1f}, supporting bearish momentum without being extreme.",
            f"Price is in the premium half of the recent range ({discount*100:.0f}%).",
            "Bearish fair value gap or order block is available for a retest entry.",
        ]

    rr = abs(tp - entry) / max(abs(entry - stop), 1e-9)
    if rr < 1.5:
        return None

    moved = abs(last - entry)
    if moved > risk * 1.0:
        return None

    ts = candles[-1]["timestamp"]
    try:
        if isinstance(ts, (int, float)):
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        else:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        valid_until = (dt + timedelta(minutes=tf_minutes(timeframe) * 4)).isoformat()
    except Exception:
        valid_until = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat()

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "direction": direction,
        "entry": round(entry, 5),
        "stop_loss": round(stop, 5),
        "take_profit": round(tp, 5),
        "rr": round(rr, 2),
        "confidence": min(92, 50 + max(bull_score, bear_score) * 6),
        "price": round(last, 5),
        "reasons": reasons,
        "valid_until": valid_until,
        "expected_duration": f"{max(1, int(tf_minutes(timeframe)/60*6))}-{max(2, int(tf_minutes(timeframe)/60*12))} hours",
        "structure": "bullish" if direction == "BUY" else "bearish",
        "premium_discount": "discount" if discount < 0.5 else "premium",
        "indicators": {
            "ema20": round(e20[-1], 5),
            "ema50": round(e50[-1], 5),
            "ema200": round(e200[-1], 5),
            "rsi": round(r, 2),
            "atr": round(a, 5),
            "volume_ok": vol_ok,
        },
    }


def scan_symbols(account_id, symbols, timeframe="H1"):
    from .tickerall_client import candles
    results = []
    errors = []
    for symbol in symbols:
        try:
            bars = candles(account_id, symbol, timeframe, 500)
            sig = analyze(bars, symbol, timeframe)
            if sig:
                results.append(sig)
        except Exception as e:
            errors.append({"symbol": symbol, "error": str(e)})
    results.sort(key=lambda x: x["confidence"], reverse=True)
    return results, errors
