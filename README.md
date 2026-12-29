# Profit Reaper Robot — Starter Build

A mobile-first Flask control panel for a hosted MT5 workflow:

- TickerAll for broker sessions, live prices, and real candles (no MetaApi)
- Gemini for chart image/document scanning
- SMC confluence signal engine
- Start/stop bot runner with demo-first safety
- Manual EcoCash payments, one-time license keys, admin approval
- Live economic calendar, security audit log, PWA manifest

This is a **testing starter**, not a finished commercial product. It intentionally defaults to signal-only mode.

## 1. Local setup

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```env
SECRET_KEY=some-long-random-string
ADMIN_EMAIL=kaundojoe@gmail.com
ADMIN_PASSWORD=choose-a-strong-password
TICKERALL_API_KEY=cf_test_xxx
GEMINI_API_KEY=your-key
LIVE_TRADING=false
DEFAULT_RISK_PCT=0.5
MAX_LOT=1.0
ECOCASH_NUMBER=0786351730
```

Run:

```bash
python app.py
```

Open http://localhost:5000.

## 2. Deploy to Render

1. Push this folder to GitHub.
2. Create a Render Web Service from the repo.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120`
5. Add environment variables:
   - `SECRET_KEY`
   - `ADMIN_EMAIL`
   - `ADMIN_PASSWORD`
   - `TICKERALL_API_KEY`
   - `GEMINI_API_KEY`
   - `LIVE_TRADING=false`
   - `DEFAULT_RISK_PCT=0.5`
   - `MAX_LOT=1.0`
   - `ECOCASH_NUMBER=0786351730`

The free Render instance sleeps after inactivity. A sleeping web service cannot run the bot loop reliably. For live automation use a paid always-on instance.

## 3. Connect a demo broker

In the dashboard:

1. Broker: MT5
2. Server: exact broker server name, e.g. `Exness-MT5Trial14`
3. Account: demo account number
4. Password: demo password

The app calls `client.sessions.start(...)` and keeps only the returned account ID. Broker passwords are not stored in SQLite.

## 4. Test order

1. Register a user.
2. Log in as admin using `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
3. Approve a test payment from the Admin tab.
4. Copy the generated key and activate it as the user.
5. Connect a TickerAll demo account.
6. Scan the market.
7. Leave `LIVE_TRADING=false` for signal-only testing.
8. Only set `LIVE_TRADING=true` after demo results are acceptable.

## 5. Important safety notes

- The app uses real TickerAll broker candles and timestamps. It does not fabricate dates.
- Gemini can misread a chart. Always verify levels.
- Auto-trading is disabled unless `LIVE_TRADING=true` and the user ticks the auto-order box.
- `MAX_LOT=1.0` is a hard cap, but risk-based sizing normally produces a much smaller lot.
- Do not deploy with the example admin password.
- SQLite is fine for testing. Use PostgreSQL before serving many users.
- Render ephemeral storage can reset the SQLite database on redeploy. Use a persistent disk or managed Postgres for production.
- One-time keys are enforced server-side. A copied key cannot be activated twice.
- This app logs security events. It does not “hack back” or identify attackers with certainty.

## 6. Disclaimer

Trading carries a high risk of loss. Signals and bot output are not financial advice. No profits are guaranteed.
