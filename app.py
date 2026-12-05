
import streamlit as st
import requests
import pandas as pd
from datetime import datetime

st.set_page_config(
    page_title="اسکنر آربیتراژ انتقالی",
    layout="wide"
)

st.title("🔎 اسکنر آربیتراژ انتقالی")

# ---------------- تنظیمات ----------------

st.sidebar.header("تنظیمات سرمایه")

budget = st.sidebar.number_input(
    "سرمایه به تومان",
    min_value=100000,
    value=5000000,
    step=500000
)

buy_fee = st.sidebar.number_input(
    "کارمزد خرید درصد",
    min_value=0.0,
    value=0.25,
    step=0.05
)

sell_fee = st.sidebar.number_input(
    "کارمزد فروش درصد",
    min_value=0.0,
    value=0.25,
    step=0.05
)

risk = st.sidebar.number_input(
    "ذخیره ریسک انتقال درصد",
    min_value=0.0,
    value=0.5,
    step=0.1
)

st.subheader("تأیید وضعیت انتقال")

withdraw_ok = st.checkbox(
    "برداشت از صرافی مبدأ فعال است"
)

deposit_ok = st.checkbox(
    "واریز به صرافی مقصد فعال است"
)

st.subheader("وضعیت صرافی‌ها")

st.write("اتصال‌های اولیه:")
st.write("✅ نوبیتکس | والکس | بیت‌پین")
st.write(
    "⏳ رمزینکس | تبدیل | او‌ام‌پی فینکس | اکسیر | بیت۲۴ | بالینکس"
)

st.caption(
    "شش صرافی در انتظار هنوز آداپتور دریافت داده ندارند."
)

# ---------------- دریافت اطلاعات ----------------

def get_json(url, params=None):
    response = requests.get(
        url,
        params=params,
        timeout=20,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    response.raise_for_status()
    return response.json()


def levels(items, divisor=1):
    result = []

    if isinstance(items, dict):
        items = list(items.values())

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
                        item.get("volume")
                    )
                )
            else:
                price, amount = item[0], item[1]

            price = float(price) / divisor
            amount = float(amount)

            if price > 0 and amount > 0:
                result.append((price, amount))

        except (ValueError, TypeError, IndexError, KeyError):
            continue

    return result


# ---------------- نوبیتکس ----------------

def nobitex():
    data = get_json(
        "https://apiv2.nobitex.ir/v3/orderbook/all"
    )

    result = {}

    for symbol, book in data.items():

        if not symbol.endswith("IRT"):
            continue

        coin = symbol[:-3]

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

    markets = data.get(
        "result", {}
    ).get("symbols", [])

    if isinstance(markets, dict):

        market_list = []

        for key, value in markets.items():

            if isinstance(value, dict):
                item = value.copy()
                item.setdefault("symbol", key)
                market_list.append(item)

        markets = market_list

    result = {}

    for market in markets:

        if not isinstance(market, dict):
            continue

        base = str(
            market.get("baseAsset", "")
        ).upper()

        quote = str(
            market.get("quoteAsset", "")
        ).upper()

        symbol = market.get("symbol", "")

        if (
            not base
            or quote not in ("TMN", "IRT")
            or not symbol
        ):
            continue

        try:
            depth = get_json(
                "https://api.wallex.ir/v1/depth",
                {"symbol": symbol}
            )

            book = depth.get(
                "result",
                depth
            )

            divisor = 10 if quote == "IRT" else 1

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


# ---------------- بیت‌پین ----------------

def bitpin():
    data = get_json(
        "https://api.bitpin.ir/api/v1/mkt/markets/"
    )

    markets = (
        data
        if isinstance(data, list)
        else data.get("results", [])
    )

    result = {}

    for market in markets:

        if not isinstance(market, dict):
            continue

        base_data = market.get(
            "currency1",
            {}
        )

        quote_data = market.get(
            "currency2",
            {}
        )

        base = (
            base_data.get("code", "")
            if isinstance(base_data, dict)
            else str(base_data)
        ).upper()

        quote = (
            quote_data.get("code", "")
            if isinstance(quote_data, dict)
            else str(quote_data)
        ).upper()

        symbol = market.get("symbol", "")

        if (
            not base
            or quote not in ("IRT", "TMN")
            or not symbol
        ):
            continue

        try:
            depth = get_json(
                "https://api.bitpin.ir/api/v1/mth/orderbook/"
                + str(symbol)
                + "/"
            )

            bids = levels(
                depth.get("bids", [])
            )

            asks = levels(
                depth.get("asks", [])
            )

            if bids and asks:
                result[base] = {
                    "bids": bids,
                    "asks": asks
                }

        except Exception:
            continue

    return result


FETCHERS = {
    "نوبیتکس": nobitex,
    "والکس": wallex,
    "بیت‌پین": bitpin
}


# ---------------- محاسبه خرید ----------------

def buy(asks, money):

    quantity = 0.0
    spent = 0.0

    for price, amount in asks:

        take = min(
            amount,
            money / price
        )

        quantity += take
        spent += take * price
        money -= take * price

        if money <= 0:
            break

    return quantity, spent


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


# ---------------- شروع اسکن ----------------

if st.button(
    "🔄 شروع اسکن",
    type="primary"
):

    if not withdraw_ok or not deposit_ok:

        st.error(
            "وضعیت برداشت و واریز را تأیید کن."
        )

    else:

        books = {}
        errors = []

        with st.spinner(
            "در حال دریافت بازارها و دفتر سفارش‌ها..."
        ):

            for name, fetcher in FETCHERS.items():

                try:
                    books[name] = fetcher()

                except Exception as error:

                    errors.append(
                        name + ": " + str(error)[:150]
                    )

        for error in errors:
            st.warning(error)

        results = []

        # ---------------- بررسی مسیرها ----------------

        for source in books:

            for destination in books:

                if source == destination:
                    continue

                common_coins = (
                    set(books[source])
                    & set(books[destination])
                )

                for coin in common_coins:

                    try:

                        buy_quantity, buy_cost = buy(
                            books[source][coin]["asks"],
                            budget / (
                                1 + buy_fee / 100
                            )
                        )

                        if (
                            buy_quantity <= 0
                            or buy_cost <= 0
                        ):
                            continue

                        received, remaining = sell(
                            books[destination][coin]["bids"],
                            buy_quantity
                        )

                        if remaining > max(
                            1e-10,
                            buy_quantity * 0.0001
                        ):
                            continue

                        total_cost = buy_cost * (
                            1 + buy_fee / 100
                        )

                        net_received = received * (
                            1 - sell_fee / 100
                        )

                        net_received *= (
                            1 - risk / 100
                        )

                        profit = (
                            net_received - total_cost
                        )

                        profit_percent = (
                            profit / total_cost * 100
                        )

                        # فقط سود مثبت

                        if (
                            profit <= 0
                            or profit_percent <= 0
                        ):
                            continue

                        results.append({

                            "ارز": coin,

                            "خرید از": source,

                            "فروش در": destination,

                            "هزینه خرید (تومان)": round(
                                total_cost
                            ),

                            "دریافتی خالص تخمینی (تومان)": round(
                                net_received
                            ),

                            "سود خالص تخمینی (تومان)": round(
                                profit
                            ),

                            "سود درصدی": round(
                                profit_percent,
                                4
                            )

                        })

                    except Exception:
                        continue

        # ---------------- نمایش نتایج ----------------

        if results:

            df = pd.DataFrame(results)

            df = df.sort_values(
                by="سود درصدی",
                ascending=False
            ).reset_index(drop=True)

            st.success(
                f"{len(df)} فرصت با سود خالص مثبت پیدا شد."
            )

            st.dataframe(
                df,
                use_container_width=True,
                hide_index=True
            )

            st.download_button(
                "دانلود نتایج CSV",
                df.to_csv(
                    index=False
                ).encode("utf-8-sig"),
                "arbitrage_results.csv",
                "text/csv"
            )

        else:

            st.info(
                "فرصت با سود خالص مثبت و عمق سفارش کافی پیدا نشد."
            )


# ---------------- پایان ----------------

st.caption(
    "آخرین اجرا: "
    + datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )
)

st.caption(
    "این نسخه آزمایشی است. سود تضمین‌شده نیست. "
    "هیچ معامله یا انتقالی انجام نمی‌شود."
)
