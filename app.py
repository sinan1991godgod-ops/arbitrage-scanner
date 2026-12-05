
import streamlit as st
import requests
import pandas as pd
import time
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

bitpin_limit = st.sidebar.slider(
    "تعداد بازار بیت‌پین در هر اسکن",
    min_value=20,
    max_value=569,
    value=50,
    step=10
)

st.info(
    "این برنامه فقط اختلاف قیمت‌ها را بررسی می‌کند. "
    "شبکه انتقال، حداقل واریز و وضعیت برداشت و واریز بررسی نمی‌شوند."
)

st.caption(
    "برای رعایت محدودیت API بیت‌پین، بین درخواست‌ها مکث انجام می‌شود. "
    "اسکن تعداد زیاد بازار ممکن است چند دقیقه طول بکشد."
)

# ---------------- ارتباط با API ----------------

SESSION = requests.Session()

SESSION.headers.update({
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
})


def get_json(url, params=None, retries=3):
    last_error = None

    for attempt in range(retries):
        try:
            response = SESSION.get(
                url,
                params=params,
                timeout=30
            )

            if response.status_code == 429:
                wait = 5 * (attempt + 1)

                retry_after = response.headers.get(
                    "Retry-After"
                )

                if retry_after:
                    try:
                        wait = max(
                            wait,
                            int(retry_after)
                        )
                    except ValueError:
                        pass

                time.sleep(wait)
                last_error = "محدودیت درخواست API (429)"
                continue

            if response.status_code >= 500:
                time.sleep(2 * (attempt + 1))
                last_error = (
                    "خطای سرور: "
                    + str(response.status_code)
                )
                continue

            response.raise_for_status()
            return response.json()

        except requests.RequestException as error:
            last_error = str(error)
            time.sleep(2 * (attempt + 1))

    raise RuntimeError(
        str(last_error or "دریافت اطلاعات ناموفق بود")
    )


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

        bids = levels(
            book.get("bids", []),
            10
        )

        asks = levels(
            book.get("asks", []),
            10
        )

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

            divisor = (
                10 if quote_currency == "IRT" else 1
            )

            bids = levels(
                book.get(
                    "bid",
                    book.get("bids", [])
                ),
                divisor
            )

            asks = levels(
                book.get(
                    "ask",
                    book.get("asks", [])
                ),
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


# ---------------- شناسایی بازار بیت‌پین ----------------

def identify_bitpin_market(market):
    if not isinstance(market, dict):
        return None, None, None

    base = str(
        market.get("base", "")
    ).upper()

    quote_currency = str(
        market.get("quote", "")
    ).upper()

    symbol = str(
        market.get("symbol", "")
    ).upper()

    if not base or quote_currency not in ("IRT", "TMN"):
        return None, None, symbol

    if not symbol:
        symbol = base + "_" + quote_currency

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
            "پاسخ بازارهای بیت‌پین نامعتبر است"
        )

    if not isinstance(markets, list):
        raise ValueError(
            "فهرست بازارهای بیت‌پین نامعتبر است"
        )

    active_markets = []

    for market in markets:
        base, quote_currency, symbol = identify_bitpin_market(
            market
        )

        if not base or not symbol:
            continue

        if market.get("tradable") is False:
            continue

        if market.get("suspended") is True:
            continue

        active_markets.append(
            (base, symbol)
        )

    st.write(
        "تعداد کل بازارهای دریافت‌شده از بیت‌پین:",
        len(markets)
    )

    st.write(
        "بازارهای فعال و قابل بررسی:",
        len(active_markets)
    )

    if not active_markets:
        raise ValueError(
            "هیچ بازار فعال تومانی در بیت‌پین پیدا نشد"
        )

    # انتخاب مرحله‌ای بازارها برای اسکن‌های متوالی
    offset = st.session_state.get(
        "bitpin_offset",
        0
    )

    limit = min(
        bitpin_limit,
        len(active_markets)
    )

    selected = []

    for i in range(limit):
        index = (offset + i) % len(active_markets)
        selected.append(active_markets[index])

    st.session_state["bitpin_offset"] = (
        offset + limit
    ) % len(active_markets)

    result = {}
    errors = []

    progress = st.progress(0)
    status = st.empty()

    for index, (base, symbol) in enumerate(selected):

        status.write(
            "در حال بررسی بازار بیت‌پین: "
            + symbol
            + " | "
            + str(index + 1)
            + " از "
            + str(len(selected))
        )

        # حدود یک درخواست در هر ثانیه
        time.sleep(1.1)

        try:
            depth_url = (
                "https://api.bitpin.org/api/v1/mth/orderbook/"
                + url_quote(symbol, safe="_")
                + "/"
            )

            depth = get_json(
                depth_url,
                retries=3
            )

            if not isinstance(depth, dict):
                errors.append(
                    symbol + ": پاسخ نامعتبر"
                )
                continue

            book = depth.get(
                "data",
                depth.get("result", depth)
            )

            if not isinstance(book, dict):
                errors.append(
                    symbol + ": ساختار دفتر سفارش نامعتبر"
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
                    symbol + ": دفتر سفارش خالی"
                )

        except Exception as error:
            errors.append(
                symbol + ": " + str(error)[:150]
            )

        progress.progress(
            (index + 1) / len(selected)
        )

    progress.empty()
    status.empty()

    st.write(
        "تعداد بازارهای بیت‌پین بررسی‌شده در این نوبت:",
        len(selected)
    )

    st.write(
        "تعداد ارزهای دارای دفتر سفارش:",
        len(result)
    )

    if errors:
        st.warning(
            "تعداد خطاهای بیت‌پین: "
            + str(len(errors))
        )

        with st.expander("مشاهده نمونه خطاها"):
            st.write(errors[:10])

    if not result:
        raise ValueError(
            "دفتر سفارش قابل استفاده از بیت‌پین دریافت نشد"
        )

    return result


# ---------------- صرافی‌ها ----------------

FETCHERS = {
    "نوبیتکس": nobitex,
    "والکس": wallex,
    "بیت‌پین": bitpin
}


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

    return quantity, spent, remaining_money


# ---------------- محاسبه فروش ----------------

def sell(bids, quantity):
    received = 0.0
    remaining = quantity

    for price, amount in bids:
        take = min(
            amount,
            remaining
        )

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

    quantity, spent, remaining_money = buy(
        asks,
        available
    )

    if quantity <= 0 or spent <= 0:
        return None

    # اگر عمق خرید برای کل سرمایه کافی نباشد
    if remaining_money > max(
        1,
        available * 0.001
    ):
        return None

    total_cost = spent * (
        1 + buy_fee / 100
    )

    transferable = quantity - withdraw_fee

    if transferable <= 0:
        return None

    received, remaining_quantity = sell(
        bids,
        transferable
    )

    # اگر عمق فروش کافی نباشد
    if remaining_quantity > max(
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
        "quantity": quantity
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

        if (
            trade
            and trade["percent"] >= target
        ):
            return current

        current *= 1.05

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

                if (
                    trade is None
                    or trade["profit"] <= 0
                ):
                    continue

                minimum = find_minimum_capital(
                    asks,
                    bids
                )

                results.append({
                    "ارز": coin,
                    "خرید از": source,
                    "فروش در": destination,
                    "سرمایه مصرفی تقریبی": round(
                        trade["cost"]
                    ),
                    "حداقل سرمایه تقریبی برای سود هدف": (
                        round(minimum)
                        if minimum is not None
                        else "پیدا نشد"
                    ),
                    "سود خالص تخمینی": round(
                        trade["profit"]
                    ),
                    "درصد سود خالص": round(
                        trade["percent"],
                        3
                    ),
                    "وضعیت شبکه انتقال": "بررسی نشده"
                })

    st.subheader("فرصت‌های احتمالی آربیتراژ")

    if results:

        df = pd.DataFrame(results)

        df = df.sort_values(
            "درصد سود خالص",
            ascending=False
        ).reset_index(drop=True)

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
            df.to_csv(
                index=False
            ).encode("utf-8-sig"),
            "arbitrage.csv",
            "text/csv"
        )

    else:
        st.info(
            "با داده‌های دریافت‌شده فرصت سود مثبت "
            "با عمق سفارش کافی پیدا نشد."
        )


st.caption(
    "آخرین زمان اجرا: "
    + datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )
)

st.warning(
    "شبکه انتقال بررسی نشده است. سود نمایش‌داده‌شده "
    "تخمینی است و تضمین سود نیست. قبل از انتقال واقعی، "
    "شبکه، حداقل واریز و کارمزد برداشت را بررسی کن. "
    "این برنامه هیچ معامله یا انتقالی انجام نمی‌دهد."
)
