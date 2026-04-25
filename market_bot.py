import asyncio
import httpx
import re
from datetime import datetime, time
import pytz
import yfinance as yf
from bs4 import BeautifulSoup
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

# ============================================================
# KONFIGURATION
# ============================================================

TELEGRAM_TOKEN = "8726097786:AAF8lrWYRop1Bi5wTOnvjlKXWO-AkAAAXKo"
CHAT_ID = "7454687163"
GROQ_API_KEY = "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"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"
TIMEZONE_DE = pytz.timezone("Europe/Berlin")
TIMEZONE_US = pytz.timezone("America/New_York")

# IBKR
IBKR_HOST = "127.0.0.1"
IBKR_PORT = 7496

# Manuels Portfolio
PORTFOLIO = ["CSPX", "PLTR", "MSFT", "NVDA"]

# ============================================================
# SYSTEM PROMPT – Elite Analyst
# ============================================================

SYSTEM_PROMPT = """Du bist ein Elite Wall Street Analyst der für Manuel arbeitet.

Deine Aufgabe: Klare, präzise Marktanalyse. Kein Bullshit. Keine unnötigen Informationen.

Stil: Direkt, professionell aber verständlich. Wie ein erfahrener Banker der seinem Kunden erklärt was los ist.

Format: Kurz und präzise. Keine langen Texte. Fakten zuerst, dann Einschätzung.

Manuels Portfolio: CSPX, PLTR, MSFT, NVDA

Wenn du eine Einschätzung gibst:
- Sage klar was du denkst
- Begründe es in 1-2 Sätzen
- Sage was Manuel tun sollte"""

# ============================================================
# KI ANALYSE
# ============================================================

async def ki_analyse(prompt: str) -> str:
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.1,
        "max_tokens": 800
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(GROQ_URL, headers=headers, json=payload)
            return r.json()["choices"][0]["message"]["content"]
    except Exception as e:
        return f"Fehler: {str(e)}"

# ============================================================
# MARKTDATEN
# ============================================================

async def hole_marktueberblick() -> str:
    daten = {}

    # Hauptindizes
    indizes = {
        "S&P 500": "SPY",
        "Nasdaq": "QQQ",
        "Dow Jones": "DIA",
        "Russell 2000": "IWM"
    }

    index_text = ""
    for name, ticker in indizes.items():
        try:
            hist = yf.Ticker(ticker).history(period="2d")
            if len(hist) >= 2:
                change = ((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100
                emoji = "📈" if change > 0 else "📉"
                index_text += f"{emoji} {name}: {'+' if change > 0 else ''}{round(change,2)}%\n"
        except:
            continue

    # VIX
    vix_text = ""
    try:
        vix = yf.Ticker("^VIX").history(period="1d")
        if not vix.empty:
            vix_wert = round(vix["Close"].iloc[-1], 1)
            if vix_wert < 15:
                vix_text = f"✅ VIX: {vix_wert} – Markt ruhig"
            elif vix_wert < 25:
                vix_text = f"😐 VIX: {vix_wert} – Normal"
            elif vix_wert < 35:
                vix_text = f"⚠️ VIX: {vix_wert} – Erhöhte Volatilität"
            else:
                vix_text = f"🚨 VIX: {vix_wert} – Extreme Volatilität!"
    except:
        pass

    # Bitcoin
    btc_text = ""
    try:
        btc = yf.Ticker("BTC-USD").history(period="2d")
        if len(btc) >= 2:
            btc_kurs = round(btc["Close"].iloc[-1], 0)
            btc_change = ((btc["Close"].iloc[-1] - btc["Close"].iloc[-2]) / btc["Close"].iloc[-2]) * 100
            btc_text = f"₿ Bitcoin: ${btc_kurs:,.0f} ({'+' if btc_change > 0 else ''}{round(btc_change,2)}%)"
    except:
        pass

    # Dollar
    dollar_text = ""
    try:
        dxy = yf.Ticker("DX-Y.NYB").history(period="2d")
        if len(dxy) >= 2:
            change = ((dxy["Close"].iloc[-1] - dxy["Close"].iloc[-2]) / dxy["Close"].iloc[-2]) * 100
            dollar_text = f"💵 Dollar: {'+' if change > 0 else ''}{round(change,2)}%"
    except:
        pass

    # Sektoren
    sektoren = {
        "Tech": "XLK",
        "Energie": "XLE",
        "Finance": "XLF",
        "Healthcare": "XLV",
        "Industrie": "XLI"
    }
    sektor_text = ""
    sektor_data = []
    for name, ticker in sektoren.items():
        try:
            hist = yf.Ticker(ticker).history(period="2d")
            if len(hist) >= 2:
                change = ((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100
                sektor_data.append((change, name))
        except:
            continue
    sektor_data.sort(reverse=True)
    for change, name in sektor_data:
        emoji = "🔥" if change > 1 else "📈" if change > 0 else "📉"
        sektor_text += f"{emoji} {name}: {'+' if change > 0 else ''}{round(change,2)}%\n"

    return {
        "indizes": index_text,
        "vix": vix_text,
        "btc": btc_text,
        "dollar": dollar_text,
        "sektoren": sektor_text
    }

# ============================================================
# FEAR & GREED
# ============================================================

async def hole_fear_greed() -> str:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(
                "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            data = r.json()
            wert = round(data["fear_and_greed"]["score"])
            if wert <= 25:
                return f"😱 Fear & Greed: {wert}/100 – Extreme Angst"
            elif wert <= 45:
                return f"😟 Fear & Greed: {wert}/100 – Angst"
            elif wert <= 55:
                return f"😐 Fear & Greed: {wert}/100 – Neutral"
            elif wert <= 75:
                return f"😊 Fear & Greed: {wert}/100 – Gier"
            else:
                return f"🤑 Fear & Greed: {wert}/100 – Extreme Gier"
    except:
        return ""

# ============================================================
# PORTFOLIO ANALYSE
# ============================================================

async def hole_portfolio() -> str:
    text = "📊 DEIN PORTFOLIO:\n\n"
    gesamt_change = []

    for ticker in PORTFOLIO:
        try:
            aktie = yf.Ticker(ticker)
            # Versuche verschiedene Exchanges
            hist = aktie.history(period="5d")

            # Falls keine Daten → versuche mit .L (London)
            if hist.empty and ticker == "CSPX":
                aktie = yf.Ticker("CSPX.L")
                hist = aktie.history(period="5d")

            if hist.empty or len(hist) < 2:
                text += f"• {ticker}: Keine Daten\n"
                continue

            kurs = round(hist["Close"].iloc[-1], 2)
            change = ((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100
            change = round(change, 2)
            gesamt_change.append(change)

            emoji = "📈" if change > 0 else "📉"
            text += f"{emoji} {ticker}: ${kurs} ({'+' if change > 0 else ''}{change}%)\n"
        except:
            text += f"• {ticker}: Fehler\n"

    if gesamt_change:
        avg = round(sum(gesamt_change) / len(gesamt_change), 2)
        text += f"\nØ Portfolio: {'+' if avg > 0 else ''}{avg}%"
        if avg <= -3.5:
            text += "\n🚨 ACHTUNG: Portfolio stark im Minus!"

    return text

# ============================================================
# NEWS
# ============================================================

async def hole_news(ticker: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(
                f"https://finviz.com/quote.ashx?t={ticker}",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            pattern = re.findall(r'class="news-link-right"[^>]*>([^<]+)', r.text)
            return "\n".join([f"• {n}" for n in pattern[:3]]) if pattern else "Keine News"
    except:
        return "Nicht verfügbar"

# ============================================================
# INSIDER TRADES
# ============================================================

async def hole_insider(ticker: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(
                f"http://openinsider.com/search?q={ticker}",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            soup = BeautifulSoup(r.text, "html.parser")
            tabelle = soup.find("table", {"class": "tinytable"})
            if not tabelle:
                return "Keine Insider-Trades"
            zeilen = tabelle.find_all("tr")[1:3]
            ergebnisse = []
            for zeile in zeilen:
                spalten = zeile.find_all("td")
                if len(spalten) > 6:
                    datum = spalten[1].text.strip()
                    name = spalten[4].text.strip()
                    typ = spalten[6].text.strip()
                    ergebnisse.append(f"• {datum} | {name} | {typ}")
            return "\n".join(ergebnisse) if ergebnisse else "Keine aktuellen Insider-Trades"
    except:
        return "Nicht verfügbar"

# ============================================================
# VOLLSTÄNDIGE MARKTANALYSE
# ============================================================

async def vollstaendige_analyse() -> str:
    markt = await hole_marktueberblick()
    fear_greed = await hole_fear_greed()
    portfolio = await hole_portfolio()

    prompt = f"""
Erstelle eine vollständige Marktanalyse für Manuel.

MARKTINDIZES:
{markt['indizes']}

VOLATILITÄT:
{markt['vix']}

STIMMUNG:
{fear_greed}

SEKTOREN:
{markt['sektoren']}

BITCOIN:
{markt['btc']}

DOLLAR:
{markt['dollar']}

MANUELS PORTFOLIO:
{portfolio}

Analysiere:
1. Wie ist der Gesamtmarkt heute?
2. Welche Sektoren sind stark/schwach?
3. Wie steht Manuels Portfolio da?
4. Was sollte Manuel heute beachten?
5. Gibt es Risiken oder Chancen?

Sei direkt und präzise. Kein Bullshit.
"""
    return await ki_analyse(prompt)

# ============================================================
# AUTOMATISCHE NACHRICHTEN
# ============================================================

async def morgen_briefing(context):
    if datetime.now(TIMEZONE_DE).weekday() >= 5:
        return

    markt = await hole_marktueberblick()
    fear_greed = await hole_fear_greed()
    portfolio = await hole_portfolio()

    # KI Analyse
    analyse = await vollstaendige_analyse()

    await context.bot.send_message(
        chat_id=CHAT_ID,
        text=(
            f"🌅 MORGEN-BRIEFING\n"
            f"{datetime.now(TIMEZONE_DE).strftime('%d.%m.%Y')}\n"
            f"{'='*30}\n\n"
            f"📈 INDIZES:\n{markt['indizes']}\n"
            f"🏭 SEKTOREN:\n{markt['sektoren']}\n"
            f"{fear_greed}\n"
            f"{markt['vix']}\n"
            f"{markt['btc']}\n\n"
            f"{portfolio}\n\n"
            f"{'='*30}\n"
            f"🧠 ANALYSE:\n{analyse}"
        )
    )

async def abend_briefing(context):
    if datetime.now(TIMEZONE_DE).weekday() >= 5:
        return

    markt = await hole_marktueberblick()
    portfolio = await hole_portfolio()
    fear_greed = await hole_fear_greed()

    prompt = f"""
Tagesabschluss-Analyse für Manuel:

INDIZES HEUTE:
{markt['indizes']}

PORTFOLIO:
{portfolio}

STIMMUNG:
{fear_greed}

Was war heute wichtig?
Was bedeutet das für morgen?
Muss Manuel heute noch etwas tun?
"""
    analyse = await ki_analyse(prompt)

    await context.bot.send_message(
        chat_id=CHAT_ID,
        text=(
            f"🌙 ABEND-BRIEFING\n"
            f"{'='*30}\n\n"
            f"📈 INDIZES:\n{markt['indizes']}\n"
            f"{portfolio}\n\n"
            f"{'='*30}\n"
            f"🧠 ANALYSE:\n{analyse}"
        )
    )

async def portfolio_alarm(context):
    """Alarm wenn Portfolio stark fällt"""
    changes = []
    for ticker in PORTFOLIO:
        try:
            t = ticker if ticker != "CSPX" else "CSPX.L"
            hist = yf.Ticker(t).history(period="2d")
            if len(hist) >= 2:
                change = ((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100
                changes.append(change)
        except:
            continue

    if not changes:
        return

    avg = sum(changes) / len(changes)
    if avg <= -3.5:
        await context.bot.send_message(
            chat_id=CHAT_ID,
            text=(
                f"🚨 PORTFOLIO ALARM!\n\n"
                f"Dein Portfolio fällt im Schnitt {round(avg,2)}%!\n\n"
                f"Tippe /analyse für vollständige Analyse."
            )
        )

    # Einzelne Aktie stark bewegt
    for ticker in PORTFOLIO:
        try:
            t = ticker if ticker != "CSPX" else "CSPX.L"
            hist = yf.Ticker(t).history(period="2d")
            if len(hist) >= 2:
                change = ((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100
                if abs(change) >= 3:
                    richtung = "steigt" if change > 0 else "fällt"
                    await context.bot.send_message(
                        chat_id=CHAT_ID,
                        text=(
                            f"{'📈' if change > 0 else '📉'} {ticker} {richtung} {round(abs(change),2)}%!\n\n"
                            f"Tippe {ticker} für Details."
                        )
                    )
        except:
            continue

async def markt_crash_alarm(context):
    """Alarm bei Markt-Crash"""
    try:
        hist = yf.Ticker("SPY").history(period="2d")
        if len(hist) >= 2:
            change = ((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100
            if change <= -2.0:
                await context.bot.send_message(
                    chat_id=CHAT_ID,
                    text=(
                        f"🚨 MARKT ALARM!\n\n"
                        f"S&P 500 fällt {round(change,2)}%!\n\n"
                        f"Tippe /analyse für vollständige Einschätzung."
                    )
                )
    except:
        pass

# ============================================================
# TELEGRAM HANDLER
# ============================================================

async def handle_nachricht(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text.lower() in ["/start", "start"]:
        await update.message.reply_text(
            "👋 Hallo Manuel!\n\n"
            "📌 BEFEHLE:\n"
            "• /analyse → Vollständige Marktanalyse\n"
            "• /portfolio → Dein Portfolio\n"
            "• /markt → Marktüberblick\n"
            "• PLTR → Aktienanalyse\n"
            "• NVDA → Aktienanalyse\n"
            "• MSFT → Aktienanalyse\n\n"
            "Automatisch:\n"
            "• 09:00 Morgen-Briefing\n"
            "• 22:00 Abend-Briefing\n"
            "• Alarm bei wichtigen Ereignissen"
        )
        return

    if text.lower() == "/analyse":
        await update.message.reply_text("⏳ Analysiere Markt und Portfolio...")
        analyse = await vollstaendige_analyse()
        markt = await hole_marktueberblick()
        portfolio = await hole_portfolio()
        await update.message.reply_text(
            f"📊 VOLLSTÄNDIGE ANALYSE\n"
            f"{'='*30}\n\n"
            f"📈 INDIZES:\n{markt['indizes']}\n"
            f"🏭 SEKTOREN:\n{markt['sektoren']}\n"
            f"{portfolio}\n\n"
            f"{'='*30}\n"
            f"🧠 EINSCHÄTZUNG:\n{analyse}"
        )
        return

    if text.lower() == "/portfolio":
        await update.message.reply_text("⏳ Lade Portfolio...")
        portfolio = await hole_portfolio()
        await update.message.reply_text(portfolio)
        return

    if text.lower() == "/markt":
        await update.message.reply_text("⏳ Lade Marktdaten...")
        markt = await hole_marktueberblick()
        fear_greed = await hole_fear_greed()
        await update.message.reply_text(
            f"📊 MARKTÜBERBLICK\n"
            f"{'='*30}\n\n"
            f"📈 INDIZES:\n{markt['indizes']}\n"
            f"🏭 SEKTOREN:\n{markt['sektoren']}\n"
            f"{fear_greed}\n"
            f"{markt['vix']}\n"
            f"{markt['btc']}\n"
            f"{markt['dollar']}"
        )
        return

    # Aktienanalyse
    if re.match(r'^[A-Za-z]{1,5}$', text):
        ticker = text.upper()
        await update.message.reply_text(f"⏳ Analysiere {ticker}...")

        # Yahoo Finance Ticker
        yf_ticker = ticker
        if ticker == "CSPX":
            yf_ticker = "CSPX.L"

        try:
            aktie = yf.Ticker(yf_ticker)
            hist = aktie.history(period="30d")
            info = aktie.info

            if hist.empty:
                await update.message.reply_text(f"Keine Daten für {ticker}.")
                return

            kurs = round(hist["Close"].iloc[-1], 2)
            change = round(((hist["Close"].iloc[-1] - hist["Close"].iloc[-2]) / hist["Close"].iloc[-2]) * 100, 2)
            vol_ratio = round(hist["Volume"].iloc[-1] / hist["Volume"].mean(), 2)
            hoch_52w = info.get("fiftyTwoWeekHigh", "?")
            tief_52w = info.get("fiftyTwoWeekLow", "?")
            name = info.get("longName", ticker)

        except Exception as e:
            await update.message.reply_text(f"Fehler: {str(e)}")
            return

        news, insider = await asyncio.gather(
            hole_news(ticker),
            hole_insider(ticker)
        )

        prompt = f"""
Analysiere {ticker} ({name}) für Manuel:

KURS: ${kurs} ({change}% heute)
VOLUMEN: {vol_ratio}x über Durchschnitt
52W HOCH: ${hoch_52w}
52W TIEF: ${tief_52w}

NEWS:
{news}

INSIDER:
{insider}

Ist das in Manuels Portfolio? {ticker in PORTFOLIO}

Bewerte:
1. Wie steht die Aktie gerade da?
2. Ist das Volumen auffällig?
3. Was sagen die News?
4. Soll Manuel halten, kaufen oder verkaufen?
Sei direkt und klar.
"""
        analyse = await ki_analyse(prompt)

        await update.message.reply_text(
            f"📊 {ticker} – {name}\n"
            f"{'='*30}\n\n"
            f"💰 Kurs: ${kurs} ({'+' if change > 0 else ''}{change}%)\n"
            f"📊 Volumen: {vol_ratio}x\n"
            f"📈 52W Hoch: ${hoch_52w}\n"
            f"📉 52W Tief: ${tief_52w}\n\n"
            f"📰 NEWS:\n{news}\n\n"
            f"🐋 INSIDER:\n{insider}\n\n"
            f"{'='*30}\n"
            f"🧠 EINSCHÄTZUNG:\n{analyse}"
        )
        return

    # Freie Frage
    antwort = await ki_analyse(text)
    await update.message.reply_text(antwort)

# ============================================================
# MAIN
# ============================================================

def main():
    print("🚀 Markt-Analyse Bot startet...")
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT, handle_nachricht))

    jq = app.job_queue
    jq.run_daily(morgen_briefing, time=time(9, 0), days=(0,1,2,3,4))
    jq.run_daily(abend_briefing, time=time(22, 0), days=(0,1,2,3,4))
    jq.run_repeating(portfolio_alarm, interval=1800, first=60)
    jq.run_repeating(markt_crash_alarm, interval=1800, first=120)

    print("✅ Bot läuft!")
    print("📅 09:00 – Morgen-Briefing")
    print("📅 22:00 – Abend-Briefing")
    print("🔄 Alle 10 Min – Portfolio-Alarm")
    print("🔄 Alle 5 Min – Crash-Alarm")
    app.run_polling()

if __name__ == "__main__":
    main()
