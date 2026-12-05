
import streamlit as st
import requests
import pandas as pd
from datetime import datetime
from urllib.parse import quote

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
    value=2.0
)

withdraw_fee = st.sidebar.number_input(
    "کارمزد برداشت ارز",
    min_value=0.0,
    value=0.0,
    format="%.8f"
)

st.subheader("تأیید انتقال")

network = st.text_input(
    "شبکه مشترک انتقال، مثل TRC20"
)

withdraw_ok = st.checkbox(
    "برداشت از مبدأ فعال است"
)

deposit_ok = st.checkbox(
    "واریز به مقصد فعال است"
)

st.caption(
    "حداقل واریز مقصد را باید در صرافی بررسی کنی."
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


# ---------------- بیت‌پین ----------------

def bitpin():
    # آدرس رسمی API عمومی بیت‌پین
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
        raise ValueError("پاسخ بازارهای بیت‌پین معتبر نیست")

    if not isinstance(markets, list):
        raise ValueError("ساختار فهرست بازارهای بیت‌پین نامعتبر است")

    result = {}
    errors = []
    checked = 0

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
            quote_currency = str(
                quote_data.get("code", "")
            ).upper()
        else:
            quote_currency = str(quote_data).upper()

        # در API بیت‌پین کد بازار معمولاً در code است
        symbol = str(
            market.get("code")
            or market.get("symbol")
            or ""
        ).upper()

        if not symbol and base and quote_currency:
            symbol = base + "_" + quote_currency

        if not base:
            continue

        if quote_currency not in ("IRT", "TMN"):
            continue

        if not symbol:
            continue

        checked += 1

        try:
            depth_url = (
                "https://api.bitpin.org/api/v1/mth/orderbook/"
                + quote(symbol, safe="")
                + "/"
            )

            depth = get_json(depth_url)

            if not isinstance(depth, dict):
                errors.append(symbol + ": پاسخ دفتر سفارش نامعتبر")
                continue

            # پشتیبانی از چند شکل پاسخ API
            book = depth.get(
                "data",
                depth.get("result", depth)
            )

            if not isinstance(book, dict):
                continue

            bids_data = book.get(
                "bids",
                book.get("bid", [])
            )

            asks_data = book.get(
                "asks",
                book.get("ask", [])
            )

            bids = levels(bids_data)
            asks = levels(asks_data)

            if bids and asks:
                result[base] = {
                    "bids": bids,
                    "asks": asks
                }

        except Exception as error:
            errors.append(
                symbol + ": " + str(error)[:120]
            )

    if not result:
        detail = " | ".join(errors[:4])

        raise ValueError(
            "دفتر سفارش قابل استفاده از بیت‌پین دریافت نشد. "
            + "بازارهای بررسی‌شده: "
            + str(checked)
            + (" | " + detail if detail else "")
        )

    return result


# ---------------- صرافی‌های فعال ----------------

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


# ---------------- محاسبه سود انتقال ----------------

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


# ---------------- تخمین حداقل سرمایه ----------------

def find_minimum_capital(asks, bids):

    amounts = []
    current = 100000

    while current < budget:
        amounts.append(current)
        current *= 1.12

    amounts.append(budget)

    for amount in amounts:

        trade = calculate_trade(
            asks,
            bids,
            amount
        )

        if trade is None:
            continue

        if trade["percent"] >= target:
            return amount, trade

    return None, None


# ---------------- وضعیت برنامه ----------------

st.subheader("وضعیت صرافی‌ها")

st.write("✅ نوبیتکس")
st.write("✅ والکس")
st.write("✅ بیت‌پین")

st.caption(
    "رمزینکس، تبدیل، او‌ام‌پی فینکس، اکسیر، "
    "بیت۲۴ و بالینکس هنوز به آداپتور جداگانه نیاز دارند."
)


# ---------------- اجرای اسکن ----------------

if st.button("🔄 شروع اسکن"):

    if not network.strip():
        st.error("نام شبکه انتقال را وارد کن.")

    elif not withdraw_ok or not deposit_ok:
        st.error(
            "فعال بودن برداشت و واریز را تأیید کن."
        )

    else:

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
                        name + ": " + str(error)[:250]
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

                    current_trade = calculate_trade(
                        asks,
                        bids,
                        budget
                    )

                    if current_trade is None:
                        continue

                    min_capital, min_trade = (
                        find_minimum_capital(
                            asks,
                            bids
                        )
                    )

                    if current_trade["profit"] <= 0:
                        continue

                    if min_capital is not None:
                        min_capital_text = round(min_capital)
                        target_status = "هدف قابل دستیابی"
                    else:
                        min_capital_text = "با بودجه فعلی پیدا نشد"
                        target_status = "هدف محقق نشد"

                    results.append({

                        "ارز": coin,

                        "خرید از": source,

                        "فروش در": destination,

                        "شبکه واردشده": network,

                        "سرمایه بررسی‌شده": round(
                            current_trade["cost"]
                        ),

                        "حداقل سرمایه تقریبی برای سود هدف": (
                            min_capital_text
                        ),

                        "سود خالص تخمینی": round(
                            current_trade["profit"]
                        ),

                        "درصد سود خالص": round(
                            current_trade["percent"],
                            3
                        ),

                        "وضعیت سود هدف": target_status
                    })

        if results:

            df = pd.DataFrame(results)

            df = df.sort_values(
                "درصد سود خالص",
                ascending=False
            )

            st.subheader("فرصت‌های بررسی‌شده")

            st.dataframe(
                df,
                use_container_width=True,
                hide_index=True
            )

            best = df.iloc[0]

            st.success(
                "بهترین مسیر فعلی: خرید از "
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
                "arbitrage.csv"
            )

        else:

            st.info(
                "با داده‌های دریافت‌شده فرصت سودده پیدا نشد."
            )


# ---------------- توضیحات ----------------

st.caption(
    "آخرین اجرا: "
    + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
)

st.caption(
    "این برنامه فقط برای مانیتورینگ است و هیچ معامله یا "
    "انتقالی انجام نمی‌دهد. شبکه مشترک و فعال بودن واریز "
    "و برداشت به‌صورت خودکار تأیید نمی‌شود. کارمزد برداشت "
    "دستی وارد می‌شود. حداقل سرمایه سود هدف تقریبی است "
    "و بر اساس دفتر سفارش لحظه‌ای محاسبه می‌شود. "
    "سود واقعی ممکن است به علت تأخیر انتقال، تغییر قیمت، "
    "کارمزد شبکه و محدودیت واریز متفاوت باشد."
)
