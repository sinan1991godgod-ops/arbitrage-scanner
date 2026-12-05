
import streamlit as st
import requests
import pandas as pd
from datetime import datetime
from urllib.parse import quote as url_quote

st.set_page_config(
    page_title="اسکنر آربیتراژ انتقالی",
    layout="wide"
)

st.title("🔎 اسکنر آربیتراژ انتقالی")

# ---------------- تنظیمات ----------------

st.sidebar.header("تنظیمات سرمایه")

budget = st.sidebar.number_input(
    "سرمایه اولیه به تومان",
    min_value=100000,
    value=5000000,
    step=500000
)

target = st.sidebar.number_input(
    "درصد سود هدف",
    min_value=0.0,
    value=1.0,
    step=0.1
)

buy_fee = st.sidebar.number_input(
    "کارمزد خرید درصد",
    min_value=0.0,
    value=0.25
)

sell_fee = st.sidebar.number_input(
    "کارمزد فروش درصد",
    min_value=0.0,
    value=0.25
)

risk = st.sidebar.number_input(
    "ذخیره ریسک تغییر قیمت و تأخیر درصد",
    min_value=0.0,
    value=2.0
)

withdraw_fee = st.sidebar.number_input(
    "کارمزد برداشت ارز",
    min_value=0.0,
    value=0.0,
    format="%.8f"
)

st.info(
    "این نسخه فقط اختلاف قیمت‌ها را بررسی می‌کند. "
    "شبکه انتقال، حداقل واریز و وضعیت برداشت و واریز بررسی نمی‌شوند."
)

# ---------------- ارتباط با API ----------------

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
})


def get_json(url, params=None):
    response = SESSION.get(
        url,
        params=params,
        timeout=25
    )
    response.raise_for_status()
    return response.json()


# ---------------- پردازش دفتر سفارش ----------------

def levels(items, divisor=1):
    result = []

    if isinstance(items, dict):
        items = items.get(
            "results",
            items.get("data", [])
        )

    if not isinstance(items, (list, tuple)):
        return result

    for item in items:
        try:
            if isinstance(item, dict):
                price = item.get(
                    "price",
                    item.get("rate")
                )

                amount = item.get(
                    "quantity",
                    item.get(
                        "amount",
                        item.get(
                            "volume",
                            item.get("vol")
                        )
                    )
                )

            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                price = item[0]
                amount = item[1]

            else:
                continue

            price = float(price)
            amount = float(amount)

            if price > 0 and amount > 0:
                result.append(
                    (price / divisor, amount)
                )

        except (ValueError, TypeError, IndexError):
            continue

    return result


# ---------------- نوبیتکس ----------------

def nobitex():
    data = get_json(
        "https://apiv2.nobitex.ir/v3/orderbook/all"
    )

    if not isinstance(data, dict):
        raise ValueError("پاسخ نوبیتکس معتبر نیست")

    result = {}

    for symbol, book in data.items():
        if not isinstance(symbol, str):
            continue

        if not symbol.endswith("IRT"):
            continue

        if not isinstance(book, dict):
            continue

        coin = symbol[:-3].upper()

        bids = levels(book.get("bids", []), 10)
        asks = levels(book.get("asks", []), 10)

        if bids and asks:
            result[coin] = {
                "bids": bids,
                "asks": asks
            }

    return result


# ---------------- والکس ----------------

def wallex():
    data = get_json(
        "https://api.wallex.ir/v1/markets"
    )

    if not isinstance(data, dict):
        raise ValueError("پاسخ والکس معتبر نیست")

    result_data = data.get("result", {})

    if not isinstance(result_data, dict):
        raise ValueError("ساختار پاسخ والکس نامعتبر است")

    markets = result_data.get("symbols", {})

    if isinstance(markets, dict):
        market_items = markets.items()

    elif isinstance(markets, list):
        market_items = [
            (m.get("symbol", ""), m)
            for m in markets
            if isinstance(m, dict)
        ]

    else:
        raise ValueError("فهرست بازارهای والکس نامعتبر است")

    result = {}

    for market_symbol, market in market_items:
        if not isinstance(market, dict):
            continue

        base = str(
            market.get("baseAsset", "")
        ).upper()

        quote_currency = str(
            market.get("quoteAsset", "")
        ).upper()

        symbol = str(
            market.get("symbol") or market_symbol
        )

        if not base or quote_currency not in ("TMN", "IRT"):
            continue

        try:
            depth = get_json(
                "https://api.wallex.ir/v1/depth",
                {"symbol": symbol}
            )

            if not isinstance(depth, dict):
                continue

            book = depth.get("result", depth)

            if not isinstance(book, dict):
                continue

            divisor = 10 if quote_currency == "IRT" else 1

            bids = levels(
                book.get("bid", book.get("bids", [])),
                divisor
            )

            asks = levels(
                book.get("ask", book.get("asks", [])),
                divisor
            )

            if bids and asks:
                result[base] = {
                    "bids": bids,
                    "asks": asks
                }

        except Exception:
            continue

    return result


# ---------------- ابزارهای شناسایی بیت‌پین ----------------

def get_currency_code(value):
    if isinstance(value, dict):
        for key in ("code", "symbol", "currency", "name"):
            if value.get(key):
                return str(value[key]).upper()

    if value is not None:
        return str(value).upper()

    return ""


def identify_bitpin_market(market):
    if not isinstance(market, dict):
        return None, None, None

    base = get_currency_code(
        market.get(
            "currency1",
            market.get(
                "base_currency",
                market.get("base")
            )
        )
    )

    quote_currency = get_currency_code(
        market.get(
            "currency2",
            market.get(
                "quote_currency",
                market.get("quote")
            )
        )
    )

    symbol = str(
        market.get("code")
        or market.get("symbol")
        or market.get("market")
        or ""
    ).upper().replace("/", "_").replace("-", "_")

    # اگر نام ارزها از فیلدهای جداگانه پیدا نشد،
    # از کد بازار کمک می‌گیریم.
    if symbol:
        parts = symbol.split("_")

        if len(parts) >= 2:
            if not base:
                base = parts[0]

            if not quote_currency:
                quote_currency = parts[-1]

    # بازارهای ریالی/تومانی
    if quote_currency in ("RLS", "RIAL"):
        quote_currency = "IRT"

    if quote_currency in ("TOMAN", "TOMANS"):
        quote_currency = "TMN"

    if not symbol and base and quote_currency:
        symbol = base + "_" + quote_currency

    if not base or quote_currency not in ("IRT", "TMN"):
        return None, None, symbol

    return base, quote_currency, symbol


# ---------------- بیت‌پین ----------------

def bitpin():
    data = get_json(
        "https://api.bitpin.org/api/v1/mkt/markets/"
    )

    if isinstance(data, list):
        markets = data

    elif isinstance(data, dict):
        markets = data.get(
            "results",
            data.get("data", [])
        )

    else:
        raise ValueError(
            "پاسخ بازارهای بیت‌پین ساختار ناشناخته دارد: "
            + str(type(data))
        )

    if not isinstance(markets, list):
        raise ValueError(
            "فهرست بازارهای بیت‌پین قابل شناسایی نیست"
        )

    st.write(
        "تعداد کل بازارهای دریافت‌شده از بیت‌پین:",
        len(markets)
    )

    if markets:
        st.write(
            "نمونه واقعی اطلاعات بازار بیت‌پین:",
            markets[:3]
        )

    result = {}
    errors = []
    checked = 0
    skipped = 0

    for market in markets:
        base, quote_currency, symbol = identify_bitpin_market(
            market
        )

        if not base or not symbol:
            skipped += 1
            continue

        checked += 1

        try:
            depth_url = (
                "https://api.bitpin.org/api/v1/mth/orderbook/"
                + url_quote(symbol, safe="")
                + "/"
            )

            depth = get_json(depth_url)

            if not isinstance(depth, dict):
                errors.append(
                    symbol + ": پاسخ دفتر سفارش نامعتبر"
                )
                continue

            book = depth.get(
                "data",
                depth.get("result", depth)
            )

            if not isinstance(book, dict):
                errors.append(
                    symbol + ": ساختار دفتر سفارش ناشناخته"
                )
                continue

            bids = levels(
                book.get(
                    "bids",
                    book.get("bid", [])
                )
            )

            asks = levels(
                book.get(
                    "asks",
                    book.get("ask", [])
                )
            )

            if bids and asks:
                result[base] = {
                    "bids": bids,
                    "asks": asks
                }
            else:
                errors.append(
                    symbol + ": دفتر سفارش خالی یا نامعتبر"
                )

        except Exception as error:
            errors.append(
                symbol + ": " + str(error)[:150]
            )

    st.write(
        "بازارهای شناسایی‌شده بیت‌پین:",
        checked
    )

    st.write(
        "بازارهای ردشده به علت ساختار نامشخص:",
        skipped
    )

    st.write(
        "ارزهای دارای دفتر سفارش قابل استفاده:",
        len(result)
    )

    if errors:
        st.write(
            "نمونه خطاهای بیت‌پین:",
            errors[:5]
        )

    if not result:
        raise ValueError(
            "دفتر سفارش قابل استفاده پیدا نشد. "
            "اطلاعات تشخیصی بالا را بررسی کن."
        )

    return result


# ---------------- صرافی‌های فعال ----------------

FETCHERS = {
    "نوبیتکس": nobitex,
    "والکس": wallex,
    "بیت‌پین": bitpin
}

st.subheader("وضعیت اتصال صرافی‌ها")

st.write(
    "🔄 نوبیتکس، والکس و بیت‌پین هنگام اسکن بررسی می‌شوند."
)

st.write(
    "⏳ رمزینکس، تبدیل، او‌ام‌پی فینکس، اکسیر، "
    "بیت۲۴ و بالینکس هنوز آداپتور ندارند."
)


# ---------------- محاسبه خرید ----------------

def buy(asks, money):
    quantity = 0.0
    spent = 0.0
    remaining_money = money

    for price, amount in asks:
        if price <= 0:
            continue

        take = min(
            amount,
            remaining_money / price
        )

        quantity += take
        spent += take * price
        remaining_money -= take * price

        if remaining_money <= 0:
            break

    return quantity, spent


# ---------------- محاسبه فروش ----------------

def sell(bids, quantity):
    received = 0.0
    remaining = quantity

    for price, amount in bids:
        take = min(amount, remaining)

        received += take * price
        remaining -= take

        if remaining <= 1e-12:
            break

    return received, remaining


# ---------------- محاسبه سود ----------------

def calculate_trade(asks, bids, investment):
    available = investment / (
        1 + buy_fee / 100
    )

    quantity, spent = buy(
        asks,
        available
    )

    if quantity <= 0 or spent <= 0:
        return None

    total_cost = spent * (
        1 + buy_fee / 100
    )

    transferable = quantity - withdraw_fee

    if transferable <= 0:
        return None

    received, remaining = sell(
        bids,
        transferable
    )

    if remaining > max(
        1e-10,
        transferable * 0.0001
    ):
        return None

    net_received = received * (
        1 - sell_fee / 100
    )

    net_received *= (
        1 - risk / 100
    )

    profit = net_received - total_cost
    percent = profit / total_cost * 100

    return {
        "cost": total_cost,
        "received": net_received,
        "profit": profit,
        "percent": percent,
        "quantity": quantity,
        "transferable": transferable
    }


# ---------------- تخمین سرمایه لازم ----------------

def find_minimum_capital(asks, bids):
    current = 100000

    while current <= budget:
        trade = calculate_trade(
            asks,
            bids,
            current
        )

        if trade and trade["percent"] >= target:
            return current

        current *= 1.10

    return None


# ---------------- اجرای اسکن ----------------

if st.button("🔄 شروع اسکن"):

    books = {}
    errors = []

    with st.spinner("دریافت اطلاعات بازارها..."):

        for name, fetch in FETCHERS.items():
            try:
                books[name] = fetch()

                st.success(
                    name
                    + " | تعداد ارزهای دارای دفتر سفارش: "
                    + str(len(books[name]))
                )

            except Exception as error:
                errors.append(
                    name + ": " + str(error)[:300]
                )

    for error in errors:
        st.warning(error)

    results = []

    for source in books:
        for destination in books:

            if source == destination:
                continue

            common_coins = (
                set(books[source])
                & set(books[destination])
            )

            for coin in common_coins:
                asks = books[source][coin]["asks"]
                bids = books[destination][coin]["bids"]

                trade = calculate_trade(
                    asks,
                    bids,
                    budget
                )

                if trade is None or trade["profit"] <= 0:
                    continue

                minimum = find_minimum_capital(
                    asks,
                    bids
                )

                results.append({
                    "ارز": coin,
                    "خرید از": source,
                    "فروش در": destination,
                    "سرمایه بررسی‌شده": round(trade["cost"]),
                    "حداقل سرمایه تقریبی برای سود هدف": (
                        round(minimum)
                        if minimum is not None
                        else "با بودجه فعلی پیدا نشد"
                    ),
                    "سود خالص تخمینی": round(trade["profit"]),
                    "درصد سود خالص": round(
                        trade["percent"], 3
                    ),
                    "وضعیت شبکه انتقال": "بررسی نشده"
                })

    if results:
        df = pd.DataFrame(results)

        df = df.sort_values(
            "درصد سود خالص",
            ascending=False
        )

        st.subheader("فرصت‌های احتمالی آربیتراژ")

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

        best = df.iloc[0]

        st.success(
            "بهترین اختلاف قیمت فعلی: خرید از "
            + str(best["خرید از"])
            + " و فروش در "
            + str(best["فروش در"])
            + " برای ارز "
            + str(best["ارز"])
        )

        st.download_button(
            "دانلود نتایج CSV",
            df.to_csv(index=False).encode("utf-8-sig"),
            "arbitrage.csv"
        )

    else:
        st.info(
            "با داده‌های دریافت‌شده فرصت سود مثبت پیدا نشد."
        )


st.caption(
    "آخرین زمان اجرا: "
    + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
)

st.warning(
    "شبکه انتقال بررسی نشده است. سود نمایش‌داده‌شده "
    "تخمینی است و تضمین سود نیست. قبل از انتقال واقعی، "
    "شبکه، حداقل واریز و کارمزد برداشت را بررسی کن. "
    "این برنامه هیچ معامله یا انتقالی انجام نمی‌دهد."
)
