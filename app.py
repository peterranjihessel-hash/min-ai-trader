import datetime
import math
import os
from pathlib import Path

import google.generativeai as genai
import pandas as pd
import streamlit as st
from ib_insync import IB, Stock, MarketOrder


st.set_page_config(
    page_title="Min EU/SE AI-Trader",
    page_icon="📈",
    layout="centered",
)

st.markdown(
    """
    <style>
    .block-container { max-width: 760px; padding-top: 1.5rem; padding-bottom: 2rem; }
    div.stButton > button { width: 100%; min-height: 2.8rem; }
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

if not LOG_FILE.exists():
    pd.DataFrame(columns=LOG_COLUMNS).to_csv(LOG_FILE, index=False)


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
    st.caption("🟢 Ansluten till IBKR (Paper Trading, port 7497)")
else:
    st.caption("🟡 Demoläge (Redo för test & AI-analys)")

col1, col2 = st.columns(2)
with col1:
    st.metric(label="Totalt Kapital", value="104 250 SEK", delta="+4 250 SEK (+4.2%)")
with col2:
    st.metric(label="Dagens Resultat", value="+680 SEK", delta="+0.65%")

st.divider()
tab1, tab2, tab3 = st.tabs(["🤖 AI-Coach", "⚙️ Robot & Regler", "📄 K4-Logg"])

with tab1:
    st.session_state.setdefault(
        "ai_system_instruction", DEFAULT_AI_SYSTEM_INSTRUCTION
    )
    st.session_state.setdefault("ai_chat_history", [])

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

    user_q = st.chat_input("Vad vill du analysera på Stockholmsbörsen eller i EU?")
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
    market = st.selectbox("Välj marknad", ["Sverige (SFB - SEK)", "Tyskland/EU (IBIS - EUR)"])
    ticker = st.text_input("Aktiesymbol (t.ex. VOLV B, ERIC B eller SAP)", value="VOLV B")
    max_amount = st.number_input("Maxbelopp per affär", min_value=500, value=5000, step=500)
    stop_loss = st.slider("Automatisk Stop-Loss (%)", 1, 15, 3)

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
