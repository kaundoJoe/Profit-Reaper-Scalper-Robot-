
import json
import os
import re

from google import genai
from PIL import Image


PROMPT = """You are a strict technical analyst. Analyse the attached trading chart or document.
Return ONLY valid JSON with this schema:
{
  "symbol": "string or unknown",
  "timeframe": "string or unknown",
  "bias": "BUY or SELL or WAIT",
  "entry": number or null,
  "stop_loss": number or null,
  "take_profit": number or null,
  "risk_reward": number or null,
  "confidence": integer 0-100,
  "market_structure": "bullish, bearish, or ranging",
  "reasons": ["reason 1", "reason 2"],
  "invalidation": "what would prove this idea wrong",
  "warning": "Trading carries a high risk of loss. This is not financial advice."
}
Use only what is visible. If price levels are unreadable, use null and set bias to WAIT.
Do not invent levels. Explain order blocks, fair value gaps, liquidity sweeps, BOS/CHOCH,
premium/discount, support/resistance, trend, momentum, volume, and volatility when visible.
"""


def scan_image(path):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    client = genai.Client(api_key=key)
    image = Image.open(path)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[PROMPT, image],
    )
    text = (response.text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        return {
            "bias": "WAIT",
            "confidence": 0,
            "reasons": ["The scanner could not read a valid chart response."],
            "raw": text,
            "warning": "Trading carries a high risk of loss. This is not financial advice.",
        }
