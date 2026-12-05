
import streamlit as st
import requests
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="اسکنر آربیتراژ انتقالی", layout="wide")
st.title("🔎 اسکنر آربیتراژ انتقالی")

st.sidebar.header("تنظیمات سرمایه")

budget = st.sidebar.number_input(
    "سرمایه به تومان",
    min_value=100000,
    value=5000000,
    step=500000
)

target = st.sidebar.number_input(
    "سود هدف درصدی",
    min_value=0.1,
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
    "ذخیره ریسک انتقال درصد",
    min_value=0.0,
    value=0.5
)

withdraw_fee = st.sidebar.number_input(
    "کارمزد برداشت ارز",
    min_value=0.0,
    value=0.0,
    format="%.8f"
)

min_deposit = st.sidebar.number_input(
    "حداقل واریز مقصد",
    min_value=0.0,
    value=0.0,
    format="%.8f"
)

st.subheader("تأیید انتقال")

network = st.text_input("شبکه مشترک انتقال")

withdraw_ok = st.checkbox("برداشت از مبدأ فعال است")
deposit_ok = st.checkbox("واریز به مقصد فعال است")

st.subheader("وضعیت صرافی‌ها")

st.write("اتصال‌های اولیه:")
st.write("✅ نوبیتکس | والکس | بیت‌پین")
st.write(
    "⏳ رمزینکس | تبدیل | او‌ام‌پی فینکس | اکسیر | بیت۲۴ | بالینکس"
)

st.caption(
    "صرافی‌های در انتظار هنوز به آداپتور API نیاز دارند."
)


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
                        item.get("volume")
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


def wallex():
    data = get_json(
        "https://api.wallex.ir/v1/markets"
    )

    if not isinstance(data, dict):
        raise ValueError(
            "پاسخ بازارهای والکس معتبر نیست"
        )

    result_data = data.get("result", {})

    if not isinstance(result_data, dict):
        raise ValueError(
            "ساختار پاسخ والکس نامعتبر است"
        )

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
        raise ValueError(
            "فهرست بازارهای والکس قابل شناسایی نیست"
        )

    result = {}

    for market_symbol, market in market_items:

        if not isinstance(market, dict):
            continue

        base = str(
            market.get("baseAsset", "")
        ).upper()

        quote = str(
            market.get("quoteAsset", "")
        ).upper()

        symbol = str(
            market.get("symbol") or market_symbol
        )

        if not base or quote not in ("TMN", "IRT"):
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

            divisor = 10 if quote == "IRT" else 1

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


def bitpin():
    data = get_json(
        "https://api.bitpin.ir/api/v1/mkt/markets/"
    )

    if isinstance(data, list):
        markets = data

    elif isinstance(data, dict):
        markets = data.get("results", [])

    else:
        raise ValueError(
            "پاسخ بازارهای بیت‌پین معتبر نیست"
        )

    result = {}

    for market in markets:

        if not isinstance(market, dict):
            continue

        base_data = market.get("currency1", {})
        quote_data = market.get("currency2", {})

        if isinstance(base_data, dict):
            base = str(
                base_data.get("code", "")
            ).upper()
        else:
            base = str(base_data).upper()

        if isinstance(quote_data, dict):
            quote = str(
                quote_data.get("code", "")
            ).upper()
        else:
            quote = str(quote_data).upper()

        symbol = str(market.get("symbol", ""))

        if not base or quote not in ("IRT", "TMN"):
            continue

        if not symbol:
            continue

        try:
            depth = get_json(
                "https://api.bitpin.ir/api/v1/mth/orderbook/"
                + symbol + "/"
            )

            if not isinstance(depth, dict):
                continue

            bids = levels(depth.get("bids", []))
            asks = levels(depth.get("asks", []))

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


if st.button("🔄 شروع اسکن"):

    if not network.strip():
        st.error("نام شبکه انتقال را وارد کن.")

    elif not withdraw_ok or not deposit_ok:
        st.error(
            "وضعیت برداشت و واریز را تأیید کن."
        )

    else:

        books = {}
        errors = []

        with st.spinner(
            "دریافت بازارها و دفتر سفارش‌ها..."
        ):

            for name, fetch in FETCHERS.items():

                try:
                    books[name] = fetch()

                    st.write(
                        name,
                        "تعداد بازار دریافت‌شده:",
                        len(books[name])
                    )

                except Exception as error:
                    errors.append(
                        name + ": " + str(error)[:200]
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

                    quantity, cost = buy(
                        asks,
                        budget / (1 + buy_fee / 100)
                    )

                    if quantity <= 0 or cost <= 0:
                        continue

                    net_quantity = max(
                        0,
                        quantity - withdraw_fee
                    )

                    if net_quantity < min_deposit:
                        continue

                    if net_quantity <= 0:
                        continue

                    received, remaining = sell(
                        bids,
                        net_quantity
                    )

                    if remaining > max(
                        1e-10,
                        net_quantity * 0.0001
                    ):
                        continue

                    total_cost = (
                        cost * (1 + buy_fee / 100)
                    )

                    net_received = (
                        received * (1 - sell_fee / 100)
                    )

                    net_received *= (
                        1 - risk / 100
                    )

                    profit = net_received - total_cost

                    profit_percent = (
                        profit / total_cost * 100
                    )

                    results.append({
                        "ارز": coin,
                        "خرید از": source,
                        "فروش در": destination,
                        "شبکه واردشده": network,
                        "هزینه خرید": round(total_cost),
                        "مبلغ فروش خالص": round(net_received),
                        "سود خالص تخمینی": round(profit),
                        "سود درصدی": round(profit_percent, 3),
                        "رسیدن به سود هدف": (
                            "بله"
                            if profit_percent >= target
                            else "خیر"
                        )
                    })

        if results:

            dataframe = pd.DataFrame(results)

            dataframe = dataframe.sort_values(
                "سود درصدی",
                ascending=False
            )

            st.subheader("نتایج بررسی")

            st.dataframe(
                dataframe,
                use_container_width=True,
                hide_index=True
            )

            st.download_button(
                "دانلود نتایج CSV",
                dataframe.to_csv(
                    index=False
                ).encode("utf-8-sig"),
                "arbitrage.csv"
            )

        else:

            st.info(
                "فرصت قابل اجرا با داده‌های دریافت‌شده پیدا نشد."
            )

st.caption(
    "آخرین اجرا: "
    + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
)

st.caption(
    "این نسخه آزمایشی است. شبکه و هزینه انتقال دستی وارد می‌شوند. "
    "فعال بودن واقعی شبکه‌ها خودکار تأیید نمی‌شود. "
    "سود تضمین‌شده نیست و هیچ معامله یا انتقالی انجام نمی‌شود."
)
