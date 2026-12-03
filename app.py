import time
from datetime import datetime
from itertools import permutations

import requests
import pandas as pd
import streamlit as st

st.set_page_config(page_title="اسکنر آربیتراژ", page_icon="📊", layout="wide")

EXCHANGES = ["نوبیتکس", "والکس", "بیت‌پین"]
COINS_DEFAULT = ["BTC", "ETH", "USDT", "LTC", "XRP", "TRX", "DOGE"]
HEADERS = {"User-Agent": "Mozilla/5.0 arbitrage-scanner/1.0", "Accept": "application/json"}
TIMEOUT = 8

def get_json(url, params=None):
    r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()

def levels(raw):
    """Normalize order book levels to [(price, quantity), ...]."""
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        try:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                p, q = float(item[0]), float(item[1])
            elif isinstance(item, dict):
                p = float(item.get("price", item.get("rate")))
                q = float(item.get("quantity", item.get("amount", item.get("vol"))))
            else:
                continue
            if p > 0 and q > 0:
                out.append((p, q))
        except (TypeError, ValueError):
            continue
    return out

def normalize_book(bids, asks, price_factor=1.0):
    b = [(p * price_factor, q) for p, q in levels(bids)]
    a = [(p * price_factor, q) for p, q in levels(asks)]
    return {"bids": sorted(b, reverse=True), "asks": sorted(a)}

@st.cache_data(ttl=4, show_spinner=False)
def fetch_nobitex():
    data = get_json("https://apiv2.nobitex.ir/v3/orderbook/all")
    result = {}
    for symbol, book in data.items():
        if symbol in ("status", "lastUpdate") or not symbol.endswith("IRT"):
            continue
        base = symbol[:-3]
        if base not in COINS_DEFAULT:
            continue
        # Nobitex IRT order-book prices are Rial; normalize to Toman.
        result[base] = normalize_book(book.get("bids", []), book.get("asks", []), 0.1)
    return result

@st.cache_data(ttl=4, show_spinner=False)
def fetch_wallex():
    markets_data = get_json("https://api.wallex.ir/v1/markets")
    symbols = markets_data.get("result", {}).get("symbols", {})
    result = {}
    for symbol, meta in symbols.items():
        base = str(meta.get("baseAsset", "")).upper()
        quote = str(meta.get("quoteAsset", "")).upper()
        if base not in COINS_DEFAULT or quote not in ("TMN", "IRT"):
            continue
        try:
            data = get_json("https://api.wallex.ir/v1/depth", params={"symbol": symbol})
            ob = data.get("result", {})
            # Wallex TMN is Toman. IRT is treated as Rial and divided by 10.
            factor = 0.1 if quote == "IRT" else 1.0
            result[base] = normalize_book(ob.get("bid", []), ob.get("ask", []), factor)
        except Exception:
            continue
    return result

@st.cache_data(ttl=4, show_spinner=False)
def fetch_bitpin():
    markets_data = get_json("https://api.bitpin.org/api/v1/mkt/markets/")
    if isinstance(markets_data, dict):
        markets = markets_data.get("results", markets_data.get("data", []))
    else:
        markets = markets_data
    result = {}
    if isinstance(markets, dict):
        markets = list(markets.values())
    for meta in markets if isinstance(markets, list) else []:
        base = str(meta.get("currency1", meta.get("base_currency", meta.get("baseAsset", "")))).upper()
        quote = str(meta.get("currency2", meta.get("quote_currency", meta.get("quoteAsset", "")))).upper()
        symbol = str(meta.get(" symbol", meta.get("symbol", meta.get("code", "")))).upper()
        if not base and "_" in symbol:
            base, quote = symbol.split("_", 1)
        if base not in COINS_DEFAULT or quote not in ("IRT", "TMN", "TOMAN"):
            continue
        if not symbol:
            symbol = f"{base}_{quote}"
        try:
            ob = get_json(f"https://api.bitpin.org/api/v1/mth/orderbook/{symbol}/")
            # Bitpin's IRT order-book prices are in Toman.
            result[base] = normalize_book(ob.get("bids", []), ob.get("asks", []), 1.0)
        except Exception:
            continue
    return result

def buy_for_budget(asks, budget):
    remaining = budget
    qty = cost = 0.0
    for price, avail in asks:
        take = min(avail, remaining / price)
        if take <= 0:
            break
        qty += take
        cost += take * price
        remaining -= take * price
        if remaining <= 1e-8:
            break
    return qty, cost

def sell_quantity(bids, qty):
    remaining = qty
    revenue = sold = 0.0
    for price, avail in bids:
        take = min(avail, remaining)
        if take <= 0:
            break
        sold += take
        revenue += take * price
        remaining -= take
        if remaining <= 1e-12:
            break
    return sold, revenue

def scan(books, budget, fees, min_profit, min_depth):
    rows = []
    for coin in COINS_DEFAULT:
        venues = [(name, data[coin]) for name, data in books.items() if coin in data]
        for (buy_name, buy_book), (sell_name, sell_book) in permutations(venues, 2):
            if not buy_book["asks"] or not sell_book["bids"]:
                continue
            qty, cost = buy_for_budget(buy_book["asks"], budget)
            if qty <= 0:
                continue
            sold, revenue = sell_quantity(sell_book["bids"], qty)
            if sold < qty * 0.999:
                continue
            buy_fee = fees.get(buy_name, 0.2) / 100
            sell_fee = fees.get(sell_name, 0.2) / 100
            total_cost = cost * (1 + buy_fee)
            net_revenue = revenue * (1 - sell_fee)
            profit = net_revenue - total_cost
            pct = profit / total_cost * 100 if total_cost else 0
            if min(cost, revenue) < min_depth:
                continue
            if pct >= min_profit:
                rows.append({
                    "ارز": coin, "خرید از": buy_name, "فروش به": sell_name,
                    "حجم تقریبی": sold, "هزینه خرید (تومان)": round(cost),
                    "دریافتی فروش (تومان)": round(revenue),
                    "سود خالص تخمینی (تومان)": round(profit),
                    "سود خالص ٪": round(pct, 3),
                })
    return sorted(rows, key=lambda x: x["سود خالص ٪"], reverse=True)

st.title("📊 اسکنر آربیتراژ چندصرافی")
st.caption("فقط نمایش فرصت؛ هیچ سفارش یا انتقالی ثبت نمی‌شود. قیمت‌ها از دفتر سفارش عمومی دریافت می‌شوند.")

with st.sidebar:
    st.header("تنظیمات")
    budget = st.number_input("بودجه هر فرصت (تومان)", min_value=100000, value=5000000, step=500000)
    min_profit = st.number_input("حداقل سود خالص قابل نمایش (%)", min_value=0.0, value=0.7, step=0.1)
    min_depth = st.number_input("حداقل ارزش معامله در هر سمت (تومان)", min_value=0, value=1000000, step=250000)
    st.markdown("**کارمزد تیکر فرضی هر صرافی**")
    fees = {}
    fees["نوبیتکس"] = st.number_input("نوبیتکس (%)", min_value=0.0, value=0.25, step=0.05)
    fees["والکس"] = st.number_input("والکس (%)", min_value=0.0, value=0.25, step=0.05)
    fees["بیت‌پین"] = st.number_input("بیت‌پین (%)", min_value=0.0, value=0.25, step=0.05)
    st.caption("کارمزدها نمونه‌اند؛ نرخ واقعی سطح حساب خودت را وارد کن.")
    refresh = st.button("🔄 دریافت دوباره قیمت‌ها", use_container_width=True)

if refresh:
    st.cache_data.clear()

st.info("مبالغ قیمت در این نسخه به تومان نرمال می‌شوند. بازارهایی که نماد یا پاسخ API آن‌ها قابل تشخیص نباشد، نادیده گرفته می‌شوند.")

books = {}
errors = []
with st.spinner("در حال دریافت دفتر سفارش‌ها..."):
    for name, fn in [
        ("نوبیتکس", fetch_nobitex),
        ("والکس", fetch_wallex),
        ("بیت‌پین", fetch_bitpin),
    ]:
        try:
            books[name] = fn()
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__}: {e}")

if errors:
    with st.expander("وضعیت اتصال و خطاها"):
        for err in errors:
            st.warning(err)

connected = {name: len(data) for name, data in books.items()}
cols = st.columns(3)
for col, name in zip(cols, EXCHANGES):
    col.metric(name, f"{connected.get(name, 0)} بازار")

rows = scan(books, budget, fees, min_profit, min_depth)
st.subheader("فرصت‌های پیدا شده")
if rows:
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.download_button("دانلود CSV فرصت‌ها", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name="arbitrage_opportunities.csv", mime="text/csv")
else:
    st.warning("با تنظیمات فعلی فرصت تأییدشده‌ای پیدا نشد. ممکن است بازارها در دسترس نباشند یا سود پس از کارمزد منفی باشد.")

st.caption(f"آخرین بررسی: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} — برای تازه‌سازی، دکمه دریافت دوباره قیمت‌ها را بزن.")

with st.expander("محدودیت‌ها و نکات مهم"):
    st.markdown("""
- این نسخه فقط فرصت بین دفتر سفارش‌های عمومی را محاسبه می‌کند؛ موجودی حساب تو را نمی‌بیند.
- فرض می‌کند بتوانی در هر دو صرافی از قبل موجودی مناسب داشته باشی؛ هزینه و زمان انتقال بین صرافی‌ها در سود محاسبه نشده است.
- کارمزدها را باید مطابق حساب خودت اصلاح کنی.
- APIها ممکن است تغییر کنند، محدودیت درخواست داشته باشند یا موقتاً پاسخ ندهند.
- به‌خاطر تفاوت واحد قیمت‌ها، هر نتیجه غیرعادی را با صفحه بازار همان صرافی تطبیق بده.
- این ابزار توصیه خرید یا فروش نیست و سود تضمینی ندارد.
""")
