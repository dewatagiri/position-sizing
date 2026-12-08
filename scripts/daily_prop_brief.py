#!/usr/bin/env python3
"""
Daily Prop Trading Automation - Kabun Method
Author: Azman Taufik (adapted from Kabun Seminar Notes)
Repository: dewatagiri/position-sizing

Generates automated daily briefings for Telegram:
- Mode 'night': Prompt 2 (Chart Structure Review night before)
- Mode 'presession': Prompt 3 (Event/Macro Check) & Prompt 7 (Daily Plan + Gated Checklist)
"""

import os
import sys
import json
import urllib.request
import datetime

# Read only from GitHub secrets. Never put a token in this file: the repo is public.
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Binance blocks US IPs (HTTP 451), and GitHub runners are in the US.
# Try Binance's market-data-only host first, then Binance.com, then Binance.US.
# All three return the same kline format.
KLINE_SOURCES = [
    ("data-api.binance.vision", "Binance"),
    ("api.binance.com", "Binance"),
    ("api.binance.us", "Binance.US"),
]
_good_host = None  # first host that worked this run, tried first next time
_source_used = set()

# (title, [sector ETFs], [example leaders])
SECTORS = [
    ("01 Semiconductors / Memory", ["SMH", "DRAM", "SOXX", "XSD"], ["NVDA", "AMD", "AVGO", "MU", "SNDK", "INTC"]),
    ("02 AI Infrastructure / Data Centers", ["DTCR", "IGV", "PSI", "PSTG", "CIBR"], ["DELL", "SMCI", "VRT", "ANET"]),
    ("03 Software / Cybersecurity", ["IGV", "CIBR", "HACK", "SKYY"], ["PLTR", "CRWD", "PANW", "FTNT", "NET"]),
    ("04 Power / Grid / Nuclear", ["GRID", "XLI", "NLR", "PAVE", "URA"], ["GEV", "CEG", "ETN", "VRT", "OKLO"]),
    ("05 Crypto / Fintech", ["ARKF", "WGMI", "BLOK", "BITO", "IBIT"], ["HOOD", "COIN", "CRCL", "MSTR"]),
    ("06 Space / Defense", ["ARKX", "ITA", "UFO", "XAR"], ["ASTS", "RKLB", "LMT", "RTX", "BA"]),
    ("07 Quantum", ["QTUM"], ["IONQ", "RGTI", "QBTS", "QUBT"]),
    ("08 Robotics / Automation", ["BOTZ", "ARKQ"], ["TSLA", "PLTR", "ACHR", "TER"]),
    ("09 Real Assets / Resources", ["GLD", "SLV", "COPX", "REMX"], ["FCX", "TECK", "SCCO", "MP", "ALB"]),
    ("10 Economy / Risk", ["IWM", "XLF", "XLE", "JETS", "SPY", "QQQ"], ["IWM", "XLF", "XLE", "JETS"]),
    ("11 Health / Biotech", ["XBI", "XLV", "IBB", "ARKG"], ["VRTX", "LLY", "MRNA", "ABBV"]),
]

WEEKEND_CHECKLIST = [
    "What is making new highs?",
    "What is holding the 8/21 trend?",
    "What is outperforming $SPY / $QQQ?",
    "Where is relative strength showing up?",
    "What is breaking out of a base?",
    "Where is volume expanding?",
]

def fetch_klines(symbol="BTCUSDT", interval="1d", limit=30):
    """Fetch candles, trying each source in KLINE_SOURCES until one answers."""
    global _good_host
    hosts = [h for h, _ in KLINE_SOURCES]
    if _good_host in hosts:
        hosts.remove(_good_host)
        hosts.insert(0, _good_host)
    for host in hosts:
        url = f"https://{host}/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
            # Format: [open_time, open, high, low, close, volume, ...]
            candles = [{
                "open": float(d[1]),
                "high": float(d[2]),
                "low": float(d[3]),
                "close": float(d[4]),
                "volume": float(d[5]),
                "time": d[0]
            } for d in data]
            if candles:
                _good_host = host
                _source_used.add(dict(KLINE_SOURCES)[host])
                print(f"Fetched {symbol} {interval} from {host}")
                return candles
        except Exception as e:
            print(f"Error fetching {symbol} {interval} from {host}: {e}")
    return []


def source_line():
    if not _source_used:
        return "⚠️ <i>Price data unavailable this run (all sources failed).</i>\n"
    return f"<i>Price data: {', '.join(sorted(_source_used))}</i>\n"

def analyze_structure(symbol="BTCUSDT"):
    """Identify Highs, Lows, Range boundaries, and key deviation checks."""
    daily = fetch_klines(symbol, "1d", 30)
    h4 = fetch_klines(symbol, "4h", 42) # ~7 days
    h1 = fetch_klines(symbol, "1h", 24)

    if not daily or not h4 or not h1:
        return None

    current_price = h1[-1]["close"]
    
    # 4H Range Estimation (last 30 bars)
    recent_h4 = h4[-30:]
    range_high = max(c["high"] for c in recent_h4)
    range_low = min(c["low"] for c in recent_h4)
    range_mid = (range_high + range_low) / 2.0

    # Count approximate touches/taps (within 0.75% of high/low)
    high_threshold = range_high * 0.9925
    low_threshold = range_low * 1.0075
    
    high_taps = sum(1 for c in recent_h4 if c["high"] >= high_threshold)
    low_taps = sum(1 for c in recent_h4 if c["low"] <= low_threshold)

    # Deviation detection (1H wick outside range closing back inside)
    last_1h = h1[-3:]
    deviation_state = "No active deviation"
    for candle in reversed(last_1h):
        if candle["high"] > range_high and candle["close"] < range_high:
            deviation_state = f"⚠️ Bull Trap / Deviation above High ({candle['high']:.2f}) -> closed back inside!"
            break
        elif candle["low"] < range_low and candle["close"] > range_low:
            deviation_state = f"⚠️ Bear Trap / Deviation below Low ({candle['low']:.2f}) -> closed back inside!"
            break

    return {
        "symbol": symbol.replace("USDT", ""),
        "current_price": current_price,
        "range_high": range_high,
        "range_low": range_low,
        "range_mid": range_mid,
        "high_taps": high_taps,
        "low_taps": low_taps,
        "deviation_state": deviation_state
    }

def send_telegram_message(text):
    """Send text formatted with HTML/Markdown to Telegram."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print("Telegram sent successfully.")
            return True
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")
        return False

def generate_night_review():
    """Prompt 2: Chart Structure Review (night before)"""
    btc = analyze_structure("BTCUSDT")
    eth = analyze_structure("ETHUSDT")
    now_myt = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    date_str = now_myt.strftime("%d %b %Y (%a)")

    msg = f"🌙 <b>KABUN NIGHT-BEFORE STRUCTURE REVIEW</b>\n"
    msg += f"📅 <b>Date:</b> {date_str} | 21:00 MYT\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━\n\n"

    for coin in [btc, eth]:
        if not coin:
            continue
        msg += f"📊 <b>{coin['symbol']}/USDT Structure</b>\n"
        msg += f"• <b>Live Price:</b> ${coin['current_price']:,.2f}\n"
        msg += f"• <b>Range High:</b> ${coin['range_high']:,.2f} (~{coin['high_taps']} taps)\n"
        msg += f"• <b>Range Low:</b> ${coin['range_low']:,.2f} (~{coin['low_taps']} taps)\n"
        msg += f"• <b>Mid-Range:</b> ${coin['range_mid']:,.2f}\n"
        msg += f"• <b>Deviation Status:</b> {coin['deviation_state']}\n\n"

    msg += source_line() + "\n"
    msg += f"🎯 <b>Kabun Setup Criteria Reminder:</b>\n"
    msg += f"1. Minimum 2 taps each side confirmed on 4H/Daily.\n"
    msg += f"2. Enter on <b>3rd tap ONLY</b> after a clear deviation on Lower Timeframe (15m/1h).\n"
    msg += f"3. Minimum 3:1 R:R (never take 2.5:1).\n\n"
    msg += f"🔗 <b>Prepare Size & Plan:</b> <a href='https://dewatagiri.github.io/position-sizing/prop.html'>Prop Firm Planner</a>\n"
    return msg

def generate_presession_brief():
    """Prompt 3 & Prompt 7: Event Check & Daily Plan with Checklist"""
    btc = analyze_structure("BTCUSDT")
    eth = analyze_structure("ETHUSDT")
    now_myt = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    date_str = now_myt.strftime("%d %b %Y (%a)")

    msg = f"☀️ <b>KABUN PRE-SESSION BRIEF & DAILY PLAN</b>\n"
    msg += f"📅 <b>Date:</b> {date_str} | 08:30 MYT\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━\n\n"

    msg += f"🚨 <b>1. Pre-Session Event & Volatility Check</b>\n"
    btc_px = f"${btc['current_price']:,.2f}" if btc else "n/a"
    eth_px = f"${eth['current_price']:,.2f}" if eth else "n/a"
    msg += f"• BTC: {btc_px} | ETH: {eth_px}\n"
    msg += f"• {source_line()}"
    msg += f"• Verify no scheduled CPI / FOMC / NFP releases during your entry window.\n"
    msg += f"• Rule: If major high-impact news spikes against daily loss limit, sit out!\n\n"

    msg += f"⏱ <b>2. Daily Schedule (MYT Timestamps)</b>\n"
    msg += f"• <b>09:00 - 11:30:</b> Asian Session review & range marking\n"
    msg += f"• <b>14:00 - 18:00:</b> London Open (Prime deviation & sweep window)\n"
    msg += f"• <b>20:30 - 23:00:</b> NY Session (Scale out / BE management)\n"
    msg += f"• <b>23:30 MYT:</b> Hard cutoff - log journal & stop trading\n\n"

    msg += f"📋 <b>3. Gated Pre-Trade Checklist (All must be YES):</b>\n"
    msg += f"[ ] HTF structure clear (Weekly > Daily > 4H > 1H)?\n"
    msg += f"[ ] Valid 2+2 taps with 3rd tap deviation confirmed?\n"
    msg += f"[ ] Minimum 3:1 R:R available (never 2.5:1)?\n"
    msg += f"[ ] Fixed 2% risk, max 5x leverage applied?\n"
    msg += f"[ ] Stop Loss placed (Price + 7-Day Time Stop)?\n"
    msg += f"[ ] Scale-in planned (50% entry / 50% retest)?\n"
    msg += f"[ ] Stop to breakeven after TP2 ready?\n"
    msg += f"[ ] Journal entry prepared?\n\n"

    msg += f"🛠 <b>Open Calculator:</b> <a href='https://dewatagiri.github.io/position-sizing/prop.html'>Bitfunded Prop Planner</a>\n"
    return msg

def generate_sector_watchlist():
    """Sector ETF + leader watchlist, with the weekend checklist on Sat/Sun MYT."""
    now_myt = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    msg = f"🗂 <b>SECTOR WATCHLIST</b> | {now_myt.strftime('%d %b %Y (%a)')}\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━\n\n"
    for title, etfs, leaders in SECTORS:
        msg += f"<b>{title}</b>\n"
        msg += f"• ETFs: {' '.join(etfs)}\n"
        msg += f"• Leaders: {' '.join(leaders)}\n\n"
    if now_myt.weekday() >= 5:
        msg += f"✅ <b>Weekend Checklist</b>\n"
        for i, q in enumerate(WEEKEND_CHECKLIST, 1):
            msg += f"{i}. {q}\n"
    return msg

if __name__ == "__main__":
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        sys.exit("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret is missing.")
    mode = sys.argv[1] if len(sys.argv) > 1 else "night"
    sent_ok = True
    if mode == "night":
        text = generate_night_review()
    elif mode == "presession":
        sent_ok = send_telegram_message(generate_presession_brief())
        text = generate_sector_watchlist()
    elif mode == "sectors":
        text = generate_sector_watchlist()
    elif mode == "test":
        text = "🤖 <b>Kabun Daily Automation Test</b>\nBot connection active and ready!"
    else:
        text = f"Unknown mode {mode}"

    sent_ok = send_telegram_message(text) and sent_ok
    if not sent_ok:
        sys.exit(1)  # show red in GitHub if Telegram did not get the message
