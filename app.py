import datetime
import math
import os
from pathlib import Path

import google.generativeai as genai
import pandas as pd
import streamlit as st
import yfinance as yf
from ib_insync import IB, Stock, MarketOrder


st.set_page_config(
    page_title="Min EU/SE AI-Trader",
    page_icon="📈",
    layout="centered",
)

st.markdown(
    """
    <style>
    :root {
        --gold: #D4AF37;
        --steel: #334155;
        --surface: #111827;
        --muted: #94A3B8;
        --gain: #34D399;
        --loss: #FB7185;
    }
    .stApp { background: radial-gradient(ellipse at 50% -18%, #1B2638 0%, #090D16 55%); }
    .block-container { max-width: 960px; padding: 1.5rem 1.4rem 2rem; }
    [data-testid="stHeader"], #MainMenu, footer { visibility: hidden; height: 0; }
    h1, h2, h3 { letter-spacing: -0.035em; }
    h1 { font-size: clamp(1.7rem, 5vw, 2.35rem); }
    [data-testid="stMetric"] {
        background: linear-gradient(145deg, #151E2D, #0E1521);
        border: 1px solid var(--steel);
        border-radius: 16px;
        padding: 1rem 1.1rem;
    }
    [data-testid="stMetricLabel"] { color: var(--muted); }
    [data-testid="stMetricValue"] { color: #F8FAFC; }
    [data-testid="stTabs"] [role="tablist"] {
        gap: .45rem; border-bottom: 1px solid var(--steel);
    }
    [data-testid="stTabs"] button[role="tab"] {
        border-radius: 11px 11px 0 0; padding: .7rem .85rem;
    }
    [data-testid="stTabs"] button[aria-selected="true"] {
        color: var(--gold); border-bottom-color: var(--gold);
    }
    div.stButton > button {
        width: 100%; min-height: 2.8rem; border-radius: 12px;
        border: 1px solid var(--steel); background: #111827;
        transition: border-color .15s ease, transform .15s ease;
    }
    div.stButton > button:hover { border-color: var(--gold); color: var(--gold); }
    [data-testid="stExpander"], [data-testid="stChatMessage"] {
        border: 1px solid var(--steel); border-radius: 16px;
        background: rgba(17, 24, 39, .78);
    }
    [data-testid="stChatInput"] { border-color: var(--steel); }
    [data-testid="stDataFrame"], [data-testid="stAlert"] { border-radius: 14px; }
    hr { border-color: #263244; }
    @media (max-width: 640px) {
        .block-container { padding: .8rem .75rem 1.2rem; }
        [data-testid="stMetric"] { padding: .75rem; }
        [data-testid="stMetricValue"] { font-size: 1.35rem; }
        [data-testid="stTabs"] button[role="tab"] { padding: .6rem .45rem; font-size: .82rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

LOG_FILE = Path(__file__).with_name("transaktionslogg_k4.csv")
LOG_COLUMNS = ["Datum", "Börs", "Aktie", "Typ", "Antal", "Pris", "Valuta"]
DEFAULT_AI_SYSTEM_INSTRUCTION = (
    "Du är en erfaren svensk och europeisk aktieanalytiker och tradingcoach. "
    "Svara rakt på sak med konkreta analyser, relevanta nyckeltal, trender och "
    "möjliga affärsidéer. Förklara kort vad siffrorna betyder och lyft fram "
    "möjligheter och risker som är direkt relevanta för frågan. Skilj fakta "
    "från tolkningar och hitta inte på data; säg tydligt när aktuella uppgifter "
    "saknas."
)
QUICK_PROMPTS = {
    "📊 Marknadsläge SE/EU": (
        "Ge en aktuell överblick över marknadsläget i Sverige och Europa. "
        "Ta upp indextrend, sektorer som sticker ut, relevanta nyckeltal och "
        "konkreta nivåer eller bevakningspunkter."
    ),
    "🎯 Hitta köplägen nu": (
        "Identifiera konkreta potentiella köplägen bland svenska och europeiska "
        "storbolag. Motivera varje idé med trend, värdering och tydliga "
        "förutsättningar som skulle stärka eller försvaga caset."
    ),
    "🛡️ Granska min risk": (
        "Hjälp mig granska riskerna i en portfölj eller affär. Ge en konkret "
        "checklista för position, nedsida, koncentration, volatilitet och "
        "händelserisk. Be om innehav och belopp om de saknas."
    ),
    "📰 Makro & Nyheter": (
        "Sammanfatta de viktigaste makrohändelserna och nyheterna som påverkar "
        "svenska och europeiska aktier. Skilj tydligt på bekräftade fakta och "
        "tolkning, och förklara möjliga effekter på räntor, valutor och sektorer."
    ),
}
POPULAR_ASSETS = {
    "VOLV B": ("Sverige (SFB - SEK)", "VOLV-B.ST"),
    "INVE B": ("Sverige (SFB - SEK)", "INVE-B.ST"),
    "ERIC B": ("Sverige (SFB - SEK)", "ERIC-B.ST"),
    "SAP": ("Tyskland/EU (IBIS - EUR)", "SAP.DE"),
    "ASML": ("Tyskland/EU (IBIS - EUR)", "ASML.AS"),
}

if not LOG_FILE.exists():
    pd.DataFrame(columns=LOG_COLUMNS).to_csv(LOG_FILE, index=False)


@st.cache_data(ttl=300)
def hamta_kursdata(symbol):
    history = yf.Ticker(symbol).history(period="3mo", interval="1d")
    if history.empty or "Close" not in history:
        return [], None
    closes = history["Close"].dropna()
    if closes.empty:
        return [], None
    return [(date, float(value)) for date, value in closes.items()], float(closes.iloc[-1])


@st.cache_data(ttl=300)
def hamta_eursek():
    history = yf.Ticker("EURSEK=X").history(period="5d", interval="1d")
    closes = history["Close"].dropna() if not history.empty else pd.Series(dtype=float)
    if closes.empty:
        return None
    return float(closes.iloc[-1])


def simulerad_kurskurva():
    today = datetime.date.today()
    points = []
    for day in range(60):
        value = 100 + day * 0.12 + math.sin(day / 4) * 2 + math.sin(day / 9) * 1.2
        points.append((today - datetime.timedelta(days=59 - day), value))
    return points


def connect_paper_ibkr():
    ib = IB()
    try:
        ib.connect("127.0.0.1", 7497, clientId=1, timeout=2)
        return ib, ""
    except Exception as exc:
        ib.disconnect()
        return None, str(exc)


def append_filled_trade(trade, ticker, exchange, currency):
    filled_quantity = int(trade.orderStatus.filled)
    fill_price = trade.orderStatus.avgFillPrice
    if filled_quantity <= 0 or not fill_price or not math.isfinite(fill_price):
        return

    row = pd.DataFrame(
        [
            {
                "Datum": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "Börs": exchange,
                "Aktie": ticker,
                "Typ": "KÖP",
                "Antal": filled_quantity,
                "Pris": fill_price,
                "Valuta": currency,
            }
        ],
        columns=LOG_COLUMNS,
    )
    row.to_csv(LOG_FILE, mode="a", header=False, index=False)


def kor_handelsregel(ib, ticker, exchange, currency, max_belopp, stop_loss_pct):
    contract = Stock(ticker.strip(), exchange, currency)
    qualified = ib.qualifyContracts(contract)
    if not qualified:
        return "IBKR kunde inte verifiera aktiesymbolen."

    market_data = ib.reqMktData(contract, "", False, False)
    ib.sleep(2)
    price = market_data.last if market_data.last and market_data.last > 0 else market_data.close

    if not price or not math.isfinite(price) or price <= 0:
        return "Kunde inte hämta ett giltigt pris. Kontrollera marknadsdata hos IBKR."

    quantity = int(max_belopp // price)
    if quantity < 1:
        return "Maxbeloppet räcker inte till en aktie vid aktuell kurs."

    trade = ib.placeOrder(contract, MarketOrder("BUY", quantity))
    trade.filledEvent += lambda filled_trade: append_filled_trade(
        filled_trade, ticker.strip(), exchange, currency
    )
    ib.sleep(3)

    stop_price = price * (1 - stop_loss_pct / 100)
    if trade.orderStatus.status == "Filled":
        fill_price = trade.orderStatus.avgFillPrice or price
        stop_price = fill_price * (1 - stop_loss_pct / 100)
        return (
            f"Köpet fylldes: {quantity} st {ticker.strip()} till cirka "
            f"{fill_price:.2f} {currency}. Beräknad stop-loss-nivå: "
            f"{stop_price:.2f} {currency} (-{stop_loss_pct}%)."
        )

    return (
        f"Ordern skickades till IBKR men är ännu inte fylld "
        f"(status: {trade.orderStatus.status}). Den loggas i K4 när den fylls. "
        f"Beräknad stop-loss-nivå från senast visad kurs: {stop_price:.2f} {currency}. "
        "Stop-loss-nivån visas som beräkning; ingen separat stop-order läggs."
    )


if "ibkr" not in st.session_state:
    st.session_state.ibkr, st.session_state.ibkr_error = connect_paper_ibkr()
ib = st.session_state.ibkr

st.title("📈 Min AI-Tradingbot (SE & EU)")
if ib and ib.isConnected():
    st.caption("🟢 Ansluten till IBKR · Paper Trading · port 7497")
else:
    st.caption("🟡 Demoläge · redo för test & AI-analys")

col1, col2 = st.columns(2)
with col1:
    st.metric(label="Totalt Kapital", value="104 250 SEK", delta="+4 250 SEK (+4.2%)")
with col2:
    st.metric(label="Dagens Resultat", value="+680 SEK", delta="↑ 0.65%")

st.divider()
tab1, tab2, tab3 = st.tabs(["🤖 AI-Coach", "⚙️ Robot & Regler", "📄 K4-Logg"])

with tab1:
    st.session_state.setdefault(
        "ai_system_instruction", DEFAULT_AI_SYSTEM_INSTRUCTION
    )
    st.session_state.setdefault("ai_chat_history", [])

    st.markdown("#### Snabbanalys")
    prompt_columns = st.columns(4)
    quick_prompt = None
    for column, (label, prompt) in zip(prompt_columns, QUICK_PROMPTS.items()):
        if column.button(label, key=f"quick_{label}"):
            quick_prompt = prompt

    with st.expander("🧠 Ändra AI-hjärna & regler"):
        st.text_area(
            "AI:ns systeminstruktion",
            key="ai_system_instruction",
            height=220,
        )

    st.subheader("Fråga din AI-marknadsanalytiker")
    for message in st.session_state.ai_chat_history:
        with st.chat_message(message["role"]):
            st.write(message["content"])

    typed_question = st.chat_input(
        "Vad vill du analysera på Stockholmsbörsen eller i EU?"
    )
    user_q = quick_prompt or typed_question
    if user_q:
        if not GEMINI_API_KEY:
            st.warning("Lägg in din GEMINI_API_KEY under Secrets för att aktivera AI-svaren.")
        else:
            with st.spinner("Analyserar marknaden..."):
                try:
                    model = genai.GenerativeModel(
                        "gemini-3.5-flash-lite",
                        system_instruction=st.session_state.ai_system_instruction,
                    )
                    chat = model.start_chat(
                        history=[
                            {
                                "role": (
                                    "model"
                                    if message["role"] == "assistant"
                                    else message["role"]
                                ),
                                "parts": [message["content"]],
                            }
                            for message in st.session_state.ai_chat_history
                        ]
                    )
                    response = chat.send_message(user_q)
                    if response.text:
                        st.session_state.ai_chat_history.extend(
                            [
                                {"role": "user", "content": user_q},
                                {"role": "assistant", "content": response.text},
                            ]
                        )
                        with st.chat_message("user"):
                            st.write(user_q)
                        with st.chat_message("assistant"):
                            st.write(response.text)
                    else:
                        st.error("AI-tjänsten returnerade inget textsvar.")
                except Exception as exc:
                    st.error(f"Det gick inte att analysera frågan via Gemini: {exc}")

with tab2:
    st.subheader("Automatiska köp- & säljregler")
    st.info(
        "Appen använder endast IBKR Paper Trading (port 7497). "
        "Demoläge skickar inga ordrar. Stop-loss visas som beräknad nivå "
        "och placeras inte automatiskt som separat order."
    )
    markets = ["Sverige (SFB - SEK)", "Tyskland/EU (IBIS - EUR)"]
    st.session_state.setdefault("market_select", markets[0])
    st.session_state.setdefault("ticker_input", "VOLV B")
    st.markdown("#### Snabbval · populära aktier")
    asset_columns = st.columns(5)
    for column, asset in zip(asset_columns, POPULAR_ASSETS):
        if column.button(asset, key=f"asset_{asset}"):
            market_name, _ = POPULAR_ASSETS[asset]
            st.session_state["market_select"] = market_name
            st.session_state["ticker_input"] = asset

    market = st.selectbox("Välj marknad", markets, key="market_select")
    ticker = st.text_input(
        "Aktiesymbol (t.ex. VOLV B, ERIC B eller SAP)", key="ticker_input"
    )
    currency = "SEK" if "Sverige" in market else "EUR"
    max_amount = st.number_input(
        f"Maxbelopp per affär ({currency})", min_value=500, value=5000, step=500
    )
    stop_loss = st.slider("Automatisk Stop-Loss (%)", 1, 15, 3)

    selected_asset = POPULAR_ASSETS.get(ticker.strip().upper())
    if selected_asset:
        chart_symbol = selected_asset[1]
    else:
        chart_symbol = ticker.strip().upper().replace(" ", "-")
        chart_symbol += ".ST" if "Sverige" in market else ".DE"
    try:
        price_history, latest_price = hamta_kursdata(chart_symbol)
    except Exception as exc:
        price_history, latest_price = [], None
        st.caption(f"Kursdata kunde inte hämtas ({exc}); visar simulerad demokurva.")

    if price_history:
        chart_points = price_history
        st.caption(f"3 månaders kursdata · {chart_symbol} · Yahoo Finance")
    else:
        chart_points = simulerad_kurskurva()
        st.caption("Simulerad demokurva · ingen aktuell kursdata tillgänglig")
    chart = pd.DataFrame(chart_points, columns=["Datum", f"Kurs ({currency})"]).set_index("Datum")
    st.line_chart(chart, y_label=f"Kurs ({currency})", color="#D4AF37")

    st.markdown("#### Risk / reward · innan order")
    if currency == "EUR":
        try:
            eursek = hamta_eursek()
        except Exception as exc:
            eursek = None
            st.caption(f"Valutakurs kunde inte hämtas ({exc}); använder uppskattning 11,00 SEK/EUR.")
        if eursek is None:
            eursek = 11.0
            st.caption("Valutakurs uppskattad till 11,00 SEK/EUR för kalkylen.")
        else:
            st.caption(f"Omräkning från livekurs: 1 EUR = {eursek:.2f} SEK.")
    else:
        eursek = 1.0

    entry_price = st.number_input(
        f"Beräknad ingångskurs ({currency})",
        min_value=0.0,
        value=float(latest_price) if latest_price else 0.0,
        step=0.1,
        format="%.2f",
    )
    if entry_price > 0:
        units = int(max_amount // entry_price)
        if units > 0:
            position_value_sek = units * entry_price * eursek
            risk_sek = position_value_sek * stop_loss / 100
            reward_sek = risk_sek * 2
            stop_price = entry_price * (1 - stop_loss / 100)
            target_price = entry_price * (1 + stop_loss * 2 / 100)
            risk_cols = st.columns(3)
            risk_cols[0].metric(
                f"Position · {position_value_sek:,.0f} SEK", f"{units} st"
            )
            risk_cols[1].metric(
                "Risk vid stop",
                f"−{risk_sek:,.0f} SEK",
                f"−{stop_loss}% · stop {stop_price:.2f} {currency}",
            )
            risk_cols[2].metric(
                "Möjlig reward · 2R",
                f"+{reward_sek:,.0f} SEK",
                f"Mål {target_price:.2f} {currency}",
            )
        else:
            st.info(f"Maxbeloppet räcker inte till en aktie vid {entry_price:.2f} {currency}.")
    else:
        st.info("Ange en ingångskurs för att räkna position, risk och möjlig reward.")

    if st.button("Kör regelkontroll & handla nu"):
        if not ticker.strip():
            st.error("Ange en aktiesymbol.")
        elif ib and ib.isConnected():
            exchange, currency = ("SFB", "SEK") if "Sverige" in market else ("IBIS", "EUR")
            try:
                result = kor_handelsregel(
                    ib, ticker, exchange, currency, max_amount, stop_loss
                )
                st.success(result)
            except Exception as exc:
                st.error(f"IBKR kunde inte genomföra regelkontrollen: {exc}")
        else:
            st.info(
                f"Simulerat läge: Bevakar {ticker.strip()} med max {max_amount} "
                f"och {stop_loss}% stop-loss. Ingen order skickas."
            )

with tab3:
    st.subheader("Transaktionslogg för deklaration")
    try:
        log_df = pd.read_csv(LOG_FILE)
    except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        st.error(f"Kunde inte läsa K4-loggen ({LOG_FILE.name}): {exc}")
    else:
        st.dataframe(log_df, width="stretch")
        st.download_button(
            label="Ladda ner CSV till Excel / K4",
            data=log_df.to_csv(index=False).encode("utf-8"),
            file_name="mina_affarer_k4.csv",
            mime="text/csv",
        )
