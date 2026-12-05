
import streamlit as st
import requests
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="اسکنر آربیتراژ", layout="wide")
st.title("🔎 اسکنر آربیتراژ انتقالی")

EXCHANGES = [
    "نوبیتکس", "والکس", "بیت‌پین", "رمزینکس",
    "تبدیل", "او‌ام‌پی فینکس", "اکسیر", "بیت۲۴", "بالینکس"
]

st.sidebar.header("تنظیمات سرمایه")
budget = st.sidebar.number_input(
    "سرمایه به تومان", min_value=100000, value=5000000, step=500000
)
target = st.sidebar.number_input(
    "سود هدف درصدی", min_value=0.1, value=1.0, step=0.1
)
buy_fee = st.sidebar.number_input("کارمزد خرید درصد", value=0.25)
sell_fee = st.sidebar.number_input("کارمزد فروش درصد", value=0.25)
risk = st.sidebar.number_input("ذخیره ریسک انتقال درصد", value=0.5)
withdraw_fee = st.sidebar.number_input(
    "کارمزد برداشت ارز", min_value=0.0, value=0.0, format="%.8f"
)
min_deposit = st.sidebar.number_input(
    "حداقل واریز مقصد", min_value=0.0, value=0.0, format="%.8f"
)

st.subheader("تأیید انتقال")
network = st.text_input("شبکه مشترک انتقال")
withdraw_ok = st.checkbox("برداشت از مبدأ فعال است")
deposit_ok = st.checkbox("واریز به مقصد فعال است")

st.subheader("وضعیت صرافی‌ها")
st.write("اتصال‌های اولیه:")
st.write("✅ نوبیتکس | والکس | بیت‌پین")
st.write("⏳ رمزینکس | تبدیل | او‌ام‌پی فینکس | اکسیر | بیت۲۴ | بالینکس")
st.caption("صرافی‌های در انتظار هنوز به آداپتور API نیاز دارند.")

def get_json(url, params=None):
    r = requests.get(
        url, params=params, timeout=15,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    r.raise_for_status()
    return r.json()

def levels(items, divisor=1):
    result = []
    for x in items:
        try:
            if isinstance(x, dict):
                price = x.get("price", x.get("rate"))
                amount = x.get(
                    "quantity", x.get("amount", x.get("volume"))
                )
            else:
                price, amount = x[0], x[1]
            if price and amount:
                result.append((float(price)/divisor, float(amount)))
        except (ValueError, TypeError, IndexError):
            continue
    return result

def nobitex():
    data = get_json("https://apiv2.nobitex.ir/v3/orderbook/all")
    result = {}
    for symbol, book in data.items():
        if not symbol.endswith("IRT"):
            continue
        coin = symbol[:-3]
        bids = levels(book.get("bids", []), 10)
        asks = levels(book.get("asks", []), 10)
        if bids and asks:
            result[coin] = {"bids": bids, "asks": asks}
    return result

def wallex():
    data = get_json("https://api.wallex.ir/v1/markets")
    markets = data.get("result", {}).get("symbols", [])
    result = {}
    for m in markets:
        base = str(m.get("baseAsset", "")).upper()
        quote = str(m.get("quoteAsset", "")).upper()
        symbol = m.get("symbol", "")
        if not base or quote not in ("TMN", "IRT"):
            continue
        try:
            d = get_json(
                "https://api.wallex.ir/v1/depth",
                {"symbol": symbol}
            )
            book = d.get("result", d)
            divisor = 10 if quote == "IRT" else 1
            bids = levels(book.get("bid", book.get("bids", [])), divisor)
            asks = levels(book.get("ask", book.get("asks", [])), divisor)
            if bids and asks:
                result[base] = {"bids": bids, "asks": asks}
        except Exception:
            continue
    return result

def bitpin():
    data = get_json("https://api.bitpin.ir/api/v1/mkt/markets/")
    markets = data if isinstance(data, list) else data.get("results", [])
    result = {}
    for m in markets:
        b = m.get("currency1", {})
        q = m.get("currency2", {})
        base = (b.get("code", "") if isinstance(b, dict) else str(b)).upper()
        quote = (q.get("code", "") if isinstance(q, dict) else str(q)).upper()
        symbol = m.get("symbol", "")
        if not base or quote not in ("IRT", "TMN"):
            continue
        try:
            d = get_json(
                "https://api.bitpin.ir/api/v1/mth/orderbook/" + symbol + "/"
            )
            bids = levels(d.get("bids", []))
            asks = levels(d.get("asks", []))
            if bids and asks:
                result[base] = {"bids": bids, "asks": asks}
        except Exception:
            continue
    return result

FETCHERS = {
    "نوبیتکس": nobitex,
    "والکس": wallex,
    "بیت‌پین": bitpin
}

def buy(asks, money):
    qty = 0.0
    spent = 0.0
    for price, amount in asks:
        take = min(amount, money / price)
        qty += take
        spent += take * price
        money -= take * price
        if money <= 0:
            break
    return qty, spent

def sell(bids, qty):
    received = 0.0
    remaining = qty
    for price, amount in bids:
        take = min(amount, remaining)
        received += take * price
        remaining -= take
        if remaining <= 1e-12:
            break
    return received, remaining

if st.button("🔄 شروع اسکن"):
    if not network.strip() or not withdraw_ok or not deposit_ok:
        st.error("ابتدا شبکه و وضعیت برداشت و واریز را تأیید کن.")
    else:
        books = {}
        errors = []

        with st.spinner("دریافت بازارها و دفتر سفارش‌ها..."):
            for name, fetch in FETCHERS.items():
                try:
                    books[name] = fetch()
                except Exception as e:
                    errors.append(name + ": " + str(e)[:120])

        for error in errors:
            st.warning(error)

        results = []

        for src in books:
            for dst in books:
                if src == dst:
                    continue

                coins = set(books[src]) & set(books[dst])

                for coin in coins:
                    qty, cost = buy(
                        books[src][coin]["asks"],
                        budget / (1 + buy_fee / 100)
                    )
                    net_qty = max(0, qty - withdraw_fee)

                    if net_qty < min_deposit or net_qty <= 0:
                        continue

                    received, remaining = sell(
                        books[dst][coin]["bids"], net_qty
                    )

                    if remaining > max(1e-10, net_qty * 0.0001):
                        continue

                    total_cost = cost * (1 + buy_fee / 100)
                    net_received = received * (1 - sell_fee / 100)
                    net_received *= (1 - risk / 100)
                    profit = net_received - total_cost
                    percent = profit / total_cost * 100

                    results.append({
                        "ارز": coin,
                        "خرید از": src,
                        "فروش در": dst,
                        "شبکه": network,
                        "هزینه خرید": round(total_cost),
                        "سود خالص تخمینی": round(profit),
                        "سود درصدی": round(percent, 3),
                        "سود هدف": "بله" if percent >= target else "خیر"
                    })

        if results:
            df = pd.DataFrame(results)
            df = df.sort_values("سود درصدی", ascending=False)
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button(
                "دانلود نتایج CSV",
                df.to_csv(index=False).encode("utf-8-sig"),
                "arbitrage.csv"
            )
        else:
            st.info("فرصت قابل اجرا با داده‌های دریافت‌شده پیدا نشد.")

st.caption("آخرین اجرا: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
st.caption(
    "این نسخه آزمایشی است. تأیید شبکه دستی است و سود تضمین‌شده نیست. "
    "هیچ معامله یا انتقالی انجام نمی‌شود."
)
