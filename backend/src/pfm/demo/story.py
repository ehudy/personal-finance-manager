"""What happens in the invented household: two people with two children, an apartment and a mortgage.

The dates count from the present day, so the demo always ends today. The amounts are the same every time.
"""

import random
from calendar import monthrange
from collections.abc import Callable
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

from pfm.db.connection import Database
from pfm.demo import markets
from pfm.demo.writer import Line, Writer
from pfm.recurring import schedules

MONTHS = 24  # of history, with the present one

BANK, DOLLARS, EUROS, OLD = "Harbor Bank", "Harbor Bank Dollars", "Harbor Bank Euros", "Student Account"
WALLET, POUNDS = "Wallet", "Travel Cash"
SAVINGS, THAMES, DEPOSIT = "Rainy Day Savings", "Thames Savings", "Two-Year Deposit"
CARD, ONLINE = "Family Card", "Online Card"
CEDAR, OLIVE = "Cedar Brokerage", "Olive Securities"
PENSION, PROVIDENT, KEREN = "Horizon Pension", "Meadow Provident Fund", "Meadow Keren Hishtalmut"
HOME, CAR, MORTGAGE = "Apartment", "Family Car", "Mortgage"

INCOME = (
    "Salary", "Freelance work", "Child allowance", "Employer contributions", "Interest", "Dividends", "Tax refunds",
    "Gifts received",
)  # fmt: skip
EXPENSES = (
    "Taxes", "Taxes: Income tax", "Taxes: National insurance",
    "Home", "Home: Mortgage interest", "Home: Municipal tax", "Home: Building committee", "Home: Repairs",
    "Home: Furniture and appliances",
    "Utilities", "Utilities: Electricity", "Utilities: Water", "Utilities: Gas", "Utilities: Internet and TV",
    "Utilities: Mobile phones",
    "Food", "Food: Supermarket", "Food: Greengrocer", "Food: Bakery", "Food: Restaurants",
    "Transport", "Transport: Fuel", "Transport: Public transport", "Transport: Parking", "Transport: Car insurance",
    "Transport: Service and repairs",
    "Health", "Health: Health fund", "Health: Pharmacy", "Health: Dentist",
    "Children", "Children: After-school care", "Children: Lessons",
    "Leisure", "Leisure: Streaming", "Leisure: Books", "Leisure: Cinema and shows", "Leisure: Sports",
    "Travel", "Travel: Flights", "Travel: Hotels", "Travel: On the way",
    "Clothing", "Presents", "Bank fees",
)  # fmt: skip


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"))


class Story:
    def __init__(self, database: Database, today: date) -> None:
        self.database, self.today = database, today
        number = today.year * 12 + today.month - 1 - (MONTHS - 1)
        self.months = [date(one // 12, one % 12 + 1, 1) for one in range(number, number + MONTHS)]
        self.first = self.months[0]
        self.rates, self.prices = markets.rates(self.first), markets.prices(self.first)
        self.random = random.Random("household")  # noqa: S311 - nothing here is secret
        self.split_on = self.day(14, 12)
        self.plans: dict[str, int] = {}  # the recurring transactions
        self.events: list[tuple[date, Callable[[], object]]] = []

    # --- Dates and amounts

    def day(self, month: int, day: int) -> date:
        """A day of a month of the story. The first month has the number 0."""
        start = self.months[month]
        return start.replace(day=min(day, monthrange(start.year, start.month)[1]))

    def end_of(self, month: int) -> date:
        return self.day(month, 31)

    def between(self, least: int, most: int) -> Decimal:
        """An amount with cents."""
        return Decimal(self.random.randint(least * 100, most * 100)) / 100

    def around(self, amount: str, percent: int) -> Decimal:
        return cents(Decimal(amount) * (100 + self.random.randint(-percent, percent)) / 100)

    def in_shekels(self, amount: Decimal, currency: str, day: date) -> Decimal:
        """What a card company charges: a little more than the rate of the day."""
        return cents(amount * self.rates[currency].on(day) * Decimal("1.022"))

    # --- Telling it

    def at(self, day: date, what: Callable[..., object], *arguments: object, **other: Any) -> None:
        self.events.append((day, partial(what, *arguments, **other)))

    def enter(self, day: date, account: str, payee: str | None, *lines: Line, **other: Any) -> None:
        self.at(day, lambda: self.writer.enter(day, account, payee, *lines, **other))

    def pay(self, day: date, account: str, payee: str, category: str, amount: Decimal | str, **other: Any) -> None:
        self.enter(day, account, payee, (category, -Decimal(amount)), **other)

    def tell(self) -> None:
        with self.database.write() as session:
            self.writer = Writer(session)
            for day in markets.twice_a_week(self.first, self.today):
                for currency, course in self.rates.items():
                    self.writer.rate(day, currency, course.on(day))
            self._begin()
        for month in range(MONTHS):
            self._month(month)
        self._journeys()
        self._investments()
        self._values()
        self._recurring()
        # Sorting keeps the order of what happens on the same day.
        waiting = sorted(self.events, key=lambda one: one[0])
        for month, start in enumerate(self.months):
            until = min(self.end_of(month), self.today)
            with self.database.write() as session:
                self.writer.session = session
                for day, happens in waiting:
                    if start <= day <= until:
                        happens()
        with self.database.write() as session:
            self.writer.session = session
            self._later()
            self._statements()
            self._budgets()

    def _begin(self) -> None:
        new, first = self.writer, self.first
        new.account_type("Loans", "liability")
        for name in INCOME:
            new.category(name, "income")
        for name in EXPENSES:
            new.category(name, "expense")
        harbor = {"institution": "Harbor Bank", "is_favorite": True}
        new.account(BANK, "Bank accounts", first, "21350.40", subtype="Joint account", reference="4410", **harbor)
        new.account(DOLLARS, "Bank accounts", first, "3200.00", currency_code="USD", institution="Harbor Bank")
        new.account(EUROS, "Bank accounts", first, "850.00", currency_code="EUR", institution="Harbor Bank")
        new.account(OLD, "Bank accounts", first, "740.15", institution="College Bank", comments="Closed.")
        new.account(WALLET, "Cash", first, "420.00", is_favorite=True)
        new.account(POUNDS, "Cash", first, "60.00", currency_code="GBP", comments="In the drawer with the passports.")
        new.account(SAVINGS, "Savings", first, "38000.00", institution="Harbor Bank")
        new.account(THAMES, "Savings", first, "4150.00", currency_code="GBP", institution="Thames Building Society")
        new.account(DEPOSIT, "Deposits", first, "60000.00", institution="Harbor Bank", comments="Interest once a year.")
        new.account(
            CARD, "Credit cards", first, "-4870.15", institution="Harbor Card", reference="2207", is_favorite=True
        )
        new.account(ONLINE, "Credit cards", first, "-312.60", institution="Harbor Card", reference="9015")
        new.account(CEDAR, "Investment accounts", first, "6500.00", currency_code="USD", institution="Cedar Brokerage")
        linked = {"linked_account_id": new.accounts[BANK], "institution": "Olive Securities"}
        new.account(OLIVE, "Investment accounts", first, "0.00", comments="Pays from Harbor Bank.", **linked)
        new.account(
            PENSION, "Pension funds", first, "412600.00", subtype="Comprehensive pension", institution="Horizon"
        )
        new.account(PROVIDENT, "Provident funds", first, "58300.00", institution="Meadow")
        new.account(KEREN, "Keren Hishtalmut", first, "96450.00", institution="Meadow")
        new.account(HOME, "Other assets", first, "2350000.00", subtype="Real estate")
        new.account(CAR, "Other assets", first, "92000.00", subtype="Vehicles", comments="Valued with a price list.")
        new.account(MORTGAGE, "Loans", first, "-846000.00", institution="Harbor Bank", reference="Until 2041")
        new.security("Acorn Semiconductors", "ACRN", "USD", "stock")
        new.security("World Shares ETF", "WRLD", "USD", "etf")
        new.security("Lantern Energy", "LNTN", "USD", "stock")
        new.security("Maple Dividend Fund", "MPLD", "USD", "mutual_fund")
        new.security("Cypress 35 Index Fund", "CYP35", "ILS", "etf", in_hundredths=True)
        new.security("State Bond 2029", "SB29", "ILS", "bond", in_hundredths=True)
        new.security("Harvest Foods", "HRVF", "ILS", "stock", in_hundredths=True)

    # --- An ordinary month

    def _month(self, month: int) -> None:
        self._income(month)
        self._bills(month)
        self._shopping(month)
        self._between_accounts(month)

    def _income(self, month: int) -> None:
        start = self.months[month]
        gross = Decimal(21400 if month < 12 else 22600) + (12000 if start.month == 4 else 0)
        pension, keren = cents(gross * 6 / 100), cents(gross * Decimal("2.5") / 100)
        tax, insurance = cents(gross * Decimal("16.8") / 100), cents(gross * Decimal("7.4") / 100)
        payslip = "With the yearly bonus" if start.month == 4 else None
        self.enter(
            self.day(month, 1), BANK, "Bluebird Software", ("Salary", gross, None, payslip),
            ("Taxes: Income tax", -tax), ("Taxes: National insurance", -insurance),
            (PENSION, -pension, None, "Own share"), (KEREN, -keren, None, "Own share"), reference="Payslip",
        )  # fmt: skip
        for account, percent in ((PENSION, "12.5"), (KEREN, "7.5")):
            share = cents(gross * Decimal(percent) / 100)
            self.enter(self.day(month, 1), account, "Bluebird Software", ("Employer contributions", share))
        self.enter(self.day(month, 9), BANK, "Olive Grove School", ("Salary", "8650.00" if month < 9 else "8980.00"))
        self.enter(self.day(month, 20), BANK, "Family Benefits Office", ("Child allowance", "342.00"))
        if month % 2 == 1:
            work, invoice = self.between(480, 720), f"INV-{40 + month}"
            self.enter(
                self.day(month, 17), THAMES, "Kingsway Translations", ("Freelance work", work), reference=invoice
            )
        if start.month % 3 == 0:
            self.at(self.end_of(month), self._interest, self.end_of(month), SAVINGS, "Harbor Bank", "0.9")
        if start.month in {6, 12}:
            self.at(self.end_of(month), self._interest, self.end_of(month), THAMES, "Thames Building Society", "1.6")
        if month in {11, 23}:
            self.at(self.day(month, 14), self._interest, self.day(month, 14), DEPOSIT, "Harbor Bank", "4.1")
        if start.month == 7:
            self.enter(self.day(month, 15), BANK, "Tax Office", ("Tax refunds", self.between(1700, 2600)))
        if start.month in {3, 10}:
            self.enter(
                self.day(month, 21), WALLET, "Grandparents", ("Gifts received", "500.00"), comment="יום הולדת שמח"
            )

    def _interest(self, day: date, account: str, payee: str, percent: str) -> None:
        interest = cents(self.writer.balance(account, day) * Decimal(percent) / 100)
        self.writer.enter(day, account, payee, ("Interest", interest))

    def _bills(self, month: int) -> None:
        """What is not planned as a recurring transaction, or was not at that time."""
        start = self.months[month]
        self.pay(self.day(month, 5), BANK, "Maple Health Fund", "Health: Health fund", "214.00")
        self.pay(self.day(month, 14), CARD, "Tonebird Mobile", "Utilities: Mobile phones", "118.00")
        if start.month not in {7, 8}:
            self.pay(self.day(month, 2), BANK, "Sunflower After-School", "Children: After-school care", "1650.00")
        if month % 2 == 0:
            self.pay(self.day(month, 15), BANK, "City of Pinewood", "Home: Municipal tax", "1142.60")
            self.pay(self.day(month, 19), BANK, "Pinewood Water", "Utilities: Water", self.between(150, 260))
        else:
            self.pay(self.day(month, 23), CARD, "Flame Gas", "Utilities: Gas", self.between(80, 170))
        if month in {2, 14}:
            self.pay(self.day(month, 8), CARD, "Shield Insurance", "Transport: Car insurance", "3870.00")
        if month in {6, 18}:
            self.pay(
                self.day(month, 24), CARD, "Corner Garage", "Transport: Service and repairs", self.between(900, 2200)
            )
        if month in {4, 9, 17, 21}:
            self.pay(self.day(month, 26), BANK, "Handy Home Repairs", "Home: Repairs", self.between(350, 1400))
        if month in {5, 13, 20}:
            self.pay(self.day(month, 13), CARD, "Bright Smile Dental", "Health: Dentist", self.between(380, 900))
        self.pay(self.end_of(month), BANK, "Harbor Bank", "Bank fees", "14.90")

    def _shopping(self, month: int) -> None:
        """In the last twelve months the shops are more expensive, and the family eats out less often."""

        def some_day() -> date:
            return self.day(month, self.random.randint(1, 28))

        for number in range(self.random.randint(5, 6)):
            total = cents(self.between(290, 690) * (Decimal("1.07") if month >= MONTHS - 12 else 1))
            if number == 0:  # not everything from the supermarket is food
                other = self.between(40, 130)
                soap: Line = ("Health: Pharmacy", -other, None, "Soap, toothpaste")
                self.enter(some_day(), CARD, "SuperFresh Market", ("Food: Supermarket", -total), soap)
            else:
                shop = "SuperFresh Mkt" if month == 0 else self.random.choice(["SuperFresh Market", "Green Basket"])
                self.pay(some_day(), CARD, shop, "Food: Supermarket", total)
        for _ in range(4):
            self.pay(some_day(), WALLET, "ירקות ופירות המושבה", "Food: Greengrocer", self.between(60, 135))
        for _ in range(3):
            self.pay(some_day(), WALLET, "מאפיית השכונה", "Food: Bakery", self.between(18, 52))
        for _ in range(self.random.randint(3, 5)):
            place = self.random.choice(["Trattoria Limone", "Noodle House", "The Blue Door", "Garden Café"])
            bill = cents(self.between(95, 340) * (Decimal("0.8") if month >= MONTHS - 12 else 1))
            self.pay(some_day(), CARD, place, "Food: Restaurants", bill)
        for _ in range(3):
            self.pay(some_day(), CARD, "Roadrunner Fuel", "Transport: Fuel", self.between(230, 340))
        self.pay(some_day(), CARD, "City Transit", "Transport: Public transport", "100.00")
        self.pay(some_day(), WALLET, "Central Parking", "Transport: Parking", self.between(12, 45))
        self.pay(some_day(), CARD, "Willow Pharmacy", "Health: Pharmacy", self.between(35, 160))
        self.pay(some_day(), ONLINE, "Paper Lantern Books", "Leisure: Books", self.between(45, 150))
        if month % 2 == 0:
            self.pay(some_day(), CARD, "Starlight Cinema", "Leisure: Cinema and shows", self.between(90, 210))
            self.pay(some_day(), CARD, "Thread & Button", "Clothing", self.between(180, 620))
        if month % 3 == 1:
            self.pay(some_day(), ONLINE, "Little Feet Shoes", "Clothing", self.between(160, 390))
            self.pay(some_day(), CARD, "Toy Harbor", "Presents", self.between(80, 260))
        if month in {3, 10, 16, 22}:
            self.pay(some_day(), CARD, "Northwood Furniture", "Home: Furniture and appliances", self.between(700, 2900))
        if month in {5, 11, 19, 22}:
            price = self.between(140, 320)
            self.pay(self.day(month, 6), ONLINE, "Thread & Button", "Clothing", price, comment="Winter jacket")
            self.enter(self.day(month, 16), ONLINE, "Thread & Button", ("Clothing", price), comment="Refund: too small")
        if month % 4 == 2:
            day = self.day(month, 11)
            price = self.between(20, 60)
            self.pay(
                day, ONLINE, "Pixel Forge", "Leisure: Books", self.in_shekels(price, "USD", day),
                original_currency="USD", original_amount=str(-price), comment="Photo editing program",
            )  # fmt: skip

    def _between_accounts(self, month: int) -> None:
        for day in (self.day(month, 4), self.day(month, 18)):
            self.at(day, self._withdraw, day)
        for card in (CARD, ONLINE):
            self.at(self.day(month, 10), self._pay_card, month, card)
        self.at(self.day(month, 27), self._save, self.day(month, 27))
        if month % 3 == 0:
            self.at(self.day(month, 6), self._buy_currency, self.day(month, 6), DOLLARS, "USD", Decimal(1300))
        if month == 2:
            day = self.day(month, 12)
            self.at(day, self._close_old_account, day)

    def _close_old_account(self, day: date) -> None:
        self.writer.enter(day, OLD, None, (BANK, -self.writer.balance(OLD, day)), comment="Closing the account")
        self.writer.archive(OLD)

    def _withdraw(self, day: date) -> None:
        if self.writer.balance(WALLET, day) < 450:
            self.writer.enter(day, BANK, None, (WALLET, "-600.00"), comment="Cash machine")

    def _pay_card(self, month: int, card: str) -> None:
        """The bank pays on the 10th what the card owed at the end of the month before."""
        before = self.first if month == 0 else self.end_of(month - 1)
        owed = self.writer.balance(card, before)
        if owed < 0:
            self.writer.enter(self.day(month, 10), BANK, "Harbor Card", (card, owed), comment="Monthly charge")

    def _save(self, day: date) -> None:
        balance = self.writer.balance(BANK, day)
        if balance > 32000:
            self.writer.enter(day, BANK, None, (SAVINGS, "-10000.00"), comment="More than we need this month")
        elif balance < 9000:
            self.writer.enter(day, SAVINGS, None, (BANK, "-8000.00"))

    def _buy_currency(self, day: date, account: str, currency: str, amount: Decimal) -> None:
        cost = cents(amount * self.rates[currency].on(day) * Decimal("1.004"))
        fee = cents(cost * Decimal("0.0015"))
        self.writer.enter(
            day, BANK, "Harbor Bank", (account, -cost, -amount), ("Bank fees", -fee, None, "Exchange fee"),
            comment="Bought at the bank",
        )  # fmt: skip

    # --- Special things

    def _journeys(self) -> None:
        """A week in London, and a year later one in Rome."""
        for month, currency, account, city in ((6, "GBP", POUNDS, "London"), (18, "EUR", EUROS, "Rome")):
            flight = self.day(month - 1, 7)
            price, seats = self.between(3400, 4600), f"Four seats to {city}"
            self.pay(flight, ONLINE, "Skylark Airways", "Travel: Flights", price, comment=seats)
            bought = self.day(month, 3)
            self.at(bought, self._buy_currency, bought, account, currency, Decimal(300))
            for number in range(8, 14):
                date_ = self.day(month, number)
                if number == 13:
                    price = self.between(520, 690)
                    self._abroad(date_, f"Hotel {city} Garden", "Travel: Hotels", price, currency)
                else:
                    self._abroad(date_, f"{city} Kitchen", "Food: Restaurants", self.between(28, 74), currency)
                    self.pay(date_, account, f"{city} Museums", "Travel: On the way", self.between(14, 46))

    def _abroad(self, day: date, payee: str, category: str, price: Decimal, currency: str) -> None:
        self.pay(
            day, CARD, payee, category, self.in_shekels(price, currency, day),
            original_currency=currency, original_amount=str(-price),
        )  # fmt: skip

    def _price(self, security: str, day: date) -> Decimal:
        """Acorn is split: four new shares for each old one."""
        price = self.prices[security].on(day)
        is_after = security == "Acorn Semiconductors" and day >= self.split_on
        return cents(price / 4) if is_after else price

    def _investments(self) -> None:
        for day in markets.twice_a_week(self.first, self.today):
            if day.weekday() == 3 or day in {self.first, self.today}:
                known = {name: self._price(name, day) for name in self.prices}
                self.at(day, lambda day=day, known=known: self.writer.prices(day, known))

        def trade(kind: str, month: int, day: int, account: str, security: str | None, **other: Any) -> None:
            on = self.day(month, day)
            if kind in {"buy", "sell"} and security is not None:
                commission = "7.50" if account == CEDAR else "12.00"
                other = {"price": self._price(security, on), "commission": commission} | other
            self.at(on, lambda: self.writer.trade(kind, on, account, security, **other))

        acorn, world = "Acorn Semiconductors", "World Shares ETF"
        lantern, maple = "Lantern Energy", "Maple Dividend Fund"
        cypress, bond, harvest = "Cypress 35 Index Fund", "State Bond 2029", "Harvest Foods"
        earlier: dict[str, Any] = {"acquired_on": self.first - timedelta(days=500), "comment": "Bought earlier"}
        trade("shares_in", 0, 2, CEDAR, world, quantity="60", amount="4980.00", **earlier)
        trade("shares_in", 0, 2, CEDAR, acorn, quantity="12", amount="3890.00", **earlier)
        for month in range(0, MONTHS, 3):
            on = self.day(month, 7)
            self.enter(on, DOLLARS, None, (CEDAR, "-1200.00"), comment="For the next purchase")
        trade("buy", 1, 12, CEDAR, lantern, quantity="60")
        trade("buy", 3, 11, CEDAR, world, quantity="24")
        trade("buy", 5, 10, CEDAR, maple, quantity="130")
        trade("sell", 7, 21, CEDAR, lantern, quantity="25")
        trade("buy", 9, 12, CEDAR, acorn, quantity="4")
        trade("sell", 12, 9, CEDAR, acorn, quantity="5", tax_withheld="38.00")
        self.at(self.split_on, lambda: self.writer.trade("split", self.split_on, None, acorn, split_new=4, split_old=1))
        trade("buy", 15, 14, CEDAR, world, quantity="26")
        trade("sell", 17, 6, CEDAR, acorn, quantity="15", tax_withheld="52.00")
        trade("sell", 19, 18, CEDAR, lantern, quantity="35", comment="Closing this position")
        # The bank asks a commission of its own for these two: one in shekels, and one in the currency of the shares.
        from_bank: dict[str, Any] = {"commission": "0.00", "fee_account_id": self.writer.accounts[BANK]}
        trade("buy", 21, 10, CEDAR, world, quantity="18", fee_amount="24.00", **from_bank)
        from_dollars: dict[str, Any] = {"commission": "6.00", "fee_account_id": self.writer.accounts[DOLLARS]}
        trade("buy", 22, 9, CEDAR, maple, quantity="15", **from_dollars)
        for month in range(2, MONTHS, 3):
            shares = 60 + (24 if month > 3 else 0) + (26 if month > 15 else 0) + (18 if month > 21 else 0)
            paid = cents(shares * Decimal("0.46"))
            trade("dividend", month, 22, CEDAR, world, amount=paid, tax_withheld=cents(paid / 4))
            trade("interest", month, 27, CEDAR, None, amount=self.between(3, 9))
            if month > 5:
                price = self._price(maple, self.day(month, 24))
                trade("reinvest", month, 24, CEDAR, maple, quantity="1.5", price=price)
        for month in (11, 23):
            trade("fee", month, 3, CEDAR, None, amount="35.00", comment="Yearly account fee")
        trade("buy", 2, 5, OLIVE, cypress, quantity="300")
        trade("buy", 4, 16, OLIVE, bond, quantity="10000")
        trade("buy", 8, 11, OLIVE, cypress, quantity="250")
        trade("sell", 11, 17, OLIVE, cypress, quantity="180")
        trade("buy", 15, 8, OLIVE, harvest, quantity="420")
        trade("dividend", 17, 25, OLIVE, harvest, amount="176.40", tax_withheld="44.10")
        trade("sell", 20, 13, OLIVE, harvest, quantity="200")
        for month in (10, 22):
            trade("interest", month, 28, OLIVE, bond, amount="325.00", tax_withheld="48.75")

    def _values(self) -> None:
        """Statements of funds, and what the apartment and the car are worth."""

        def state(month: int, account: str, percent: str, comment: str | None = None) -> None:
            on = self.end_of(month)
            if on > self.today:
                return

            def do() -> None:
                before = self.writer.balance(account, on)
                self.writer.value(on, account, cents(before * (100 + Decimal(percent)) / 100), comment)

            self.at(on, do)

        growth = ("1.4", "-0.8", "2.3", "1.9", "0.6", "2.1", "-1.1", "1.7")
        for month, percent in zip(range(2, MONTHS, 3), growth, strict=True):
            stated = month if self.end_of(month) <= self.today else month - 1
            state(stated, PENSION, percent, "Quarterly statement")
            state(stated, KEREN, percent)
        for month, percent in ((5, "3.1"), (11, "2.2"), (17, "1.5"), (21, "1.8")):
            state(month, PROVIDENT, percent)
        for month in (4, 16):
            self.enter(self.day(month, 12), PROVIDENT, None, (BANK, "7000.00"), comment="Yearly deposit")
        state(10, HOME, "3.2", "Sales in the neighborhood")
        state(20, HOME, "2.1", "Sales in the neighborhood")
        state(5, CAR, "-9")
        state(14, CAR, "-11")  # so long ago that it is only an estimate by now

    def _recurring(self) -> None:
        """The plans begin three months ago. Before that, the same payments were typed every month."""
        begin = MONTHS - 4
        owed = Decimal(846000)
        interest = {}
        for month in range(MONTHS):
            interest[month] = cents(owed * Decimal("0.0032"))
            owed -= Decimal(5480) - interest[month]

        def mortgage(month: int) -> tuple[Line, Line]:
            return (MORTGAGE, interest[month] - 5480), ("Home: Mortgage interest", -interest[month])

        always: tuple[tuple[int, str, str | None, Line], ...] = (
            (3, BANK, "Maple Street 12 Committee", ("Home: Building committee", "-320.00")),
            (11, BANK, None, (SAVINGS, "-1500.00")),
            (12, CARD, "Quickline Internet", ("Utilities: Internet and TV", "-149.00")),
            (16, ONLINE, "Moonbeam Streaming", ("Leisure: Streaming", "-54.90")),
        )
        for month in range(begin):
            for day, account, payee, line in always:
                self.enter(self.day(month, day), account, payee, line)
            self.enter(self.day(month, 10), BANK, "Harbor Bank Mortgages", *mortgage(month))
            self.pay(self.day(month, 22), CARD, "Harbor Swimming Club", "Leisure: Sports", "189.00")
            self.pay(self.day(month, 25), BANK, "Allegro Music School", "Children: Lessons", "520.00")
            if month % 2 == 1:
                self.pay(
                    self.day(month, 18), BANK, "Pinewood Electric", "Utilities: Electricity", self._electricity(month)
                )

        def plan(name: str, first: date, account: str, payee: str | None, *lines: Line, **other: Any) -> None:
            def do() -> None:
                self.plans[name] = self.writer.repeat(first, account, payee, *lines, **other)

            self.at(self.day(begin, 1), do)

        for day, account, payee, line in always:
            plan(line[0], self.day(begin, day), account, payee, line)
        plan("lessons", self.day(begin, 4), BANK, "Allegro Music School", ("Children: Lessons", "-130.00"), unit="week")
        plan(
            "washing", self.day(begin, 21), CARD, "Northwood Furniture", ("Home: Furniture and appliances", "-289.00"),
            times=10, comment="Washing machine in ten payments",
        )  # fmt: skip
        by_hand: dict[str, Any] = {"is_automatic": False}
        varies: dict[str, Any] = {"is_automatic": False, "is_variable": True}
        plan("mortgage", self.day(begin, 10), BANK, "Harbor Bank Mortgages", *mortgage(begin), **varies)
        plan("pool", self.day(begin, 22), CARD, "Harbor Swimming Club", ("Leisure: Sports", "-189.00"), **by_hand)
        plan(
            "power", self.day(begin + 1, 18), BANK, "Pinewood Electric", ("Utilities: Electricity", "-640.00"),
            interval=2, **varies,
        )  # fmt: skip
        plan(
            "insurance", self.today + timedelta(days=38), CARD, "Shield Insurance",
            ("Transport: Car insurance", "-4050.00"), unit="year", remind_days=30, **by_hand,
        )  # fmt: skip
        plan("magazine", self.day(begin, 13), ONLINE, "Wide World Magazine", ("Leisure: Books", "-39.00"))
        self.at(self.day(begin + 1, 20), self._pause, "magazine")
        for number in range((self.today - self.day(begin, 1)).days + 1):
            morning = self.day(begin, 1) + timedelta(days=number)
            self.at(morning, lambda now=morning: schedules.process(self.writer.session, now))

        def approve(name: str, on: date, payee: str, *lines: Line) -> None:
            self.at(on, lambda: self.writer.approve(self.plans[name], on, BANK, payee, *lines))

        for month in range(begin, MONTHS):
            approve("mortgage", self.day(month, 10), "Harbor Bank Mortgages", *mortgage(month))
        # Only the last date of each still waits for the user.
        pool = [day for day in (self.day(month, 22) for month in range(begin, MONTHS)) if day <= self.today]
        for on in pool[:-1]:
            self.at(on, lambda on=on: schedules.enter_occurrence(self.writer.session, self.plans["pool"], on))
        power = [month for month in range(begin + 1, MONTHS, 2) if self.day(month, 18) <= self.today]
        for month in power[:-1]:
            bill = ("Utilities: Electricity", -self._electricity(month))
            approve("power", self.day(month, 18), "Pinewood Electric", bill)

    def _pause(self, name: str) -> None:
        schedule = self.plans[name]
        day = self.day(MONTHS - 3, 20)
        schedules.set_status(self.writer.session, schedule, schedules.NewStatus(version=1, status="paused"), day)

    def _electricity(self, month: int) -> Decimal:
        """Heating in winter, and cooling in summer."""
        return self.around("890" if self.months[month].month in {1, 2, 7, 8, 9} else "520", 12)

    # --- The end: what lies ahead, statements and budgets

    def _later(self) -> None:
        soon = [self.today + timedelta(days=days) for days in (9, 16, 24, 40)]
        self.writer.enter(soon[0], BANK, "Bright Smile Dental", ("Health: Dentist", "-640.00"), comment="Appointment")
        self.writer.enter(soon[1], CARD, "Skylark Airways", ("Travel: Flights", "-2960.00"), comment="Spring holiday")
        self.writer.enter(soon[2], BANK, "Vehicle Licensing Office", ("Transport", "-1240.00"))
        self.writer.enter(soon[3], BANK, "Tax Office", ("Tax refunds", "1350.00"), comment="Announced by letter")
        yesterday = self.today - timedelta(days=1)
        self.writer.delete(self.writer.enter(yesterday, WALLET, "Central Parking", ("Transport: Parking", "-18.00")))
        self.writer.delete(
            self.writer.enter(yesterday, CARD, "Noodle House", ("Food: Restaurants", "-126.00"), comment="Typed twice")
        )
        self.writer.merge_payees("SuperFresh Mkt", "SuperFresh Market")
        shown = schedules.read_recurring(self.writer.session, self.today).unseen
        schedules.acknowledge(self.writer.session, [one.key for one in shown])

    def _statements(self) -> None:
        """The last two months are still open, and one statement was begun but not finished.

        One was completed with an adjustment, one with a difference that is only written down, and in the open one
        a small difference will remain after everything is ticked.
        """
        last_of_savings = max(month for month in range(MONTHS - 5) if month % 3 == 2)
        for month in range(MONTHS - 2):
            start, end = self.months[month], self.end_of(month)
            self.writer.reconcile(BANK, start, end)
            self.writer.reconcile(ONLINE, start, end)
            if month < MONTHS - 3:
                self.writer.reconcile(CARD, start, end)
            if month % 3 == 2 and month < last_of_savings:
                self.writer.reconcile(SAVINGS, self.months[month - 2], end)
        start, end = self.months[last_of_savings - 2], self.end_of(last_of_savings)
        reason = "Account fee without a letter from the bank"
        self.writer.reconcile(SAVINGS, start, end, "-18.50", reason, adjusts=True)
        reason = "The bank charged 1.50 too much for the card. Waiting for an answer."
        self.writer.reconcile(DOLLARS, self.first, self.end_of(MONTHS - 4), "-1.50", reason)
        self.writer.begin_statement(CARD, self.months[MONTHS - 3], self.end_of(MONTHS - 3), "-3.20")

    def _budgets(self) -> None:
        plan = self.writer.budget
        for year in sorted({one.year for one in self.months}):
            is_now = year == self.today.year
            plan(year, None, "month", "21500.00" if is_now else "20500.00")
            plan(year, "Food", "month", "4400.00" if is_now else "4200.00")
            plan(year, "Food: Restaurants", "month", "900.00")
            plan(year, "Transport", "month", "1350.00")
            plan(year, "Leisure", "month", "420.00", carry_forward=True)
            plan(year, "Clothing", "quarter", "1400.00", carry_forward=True)
            plan(year, "Utilities", "month", "850.00" if is_now else "800.00")
            plan(year, "Home: Repairs", "year", "3000.00")
            plan(year, "Travel", "year", "12000.00" if is_now else "9000.00")


def tell(path: Path, today: date | None = None) -> None:
    """Write the whole story into an empty database."""
    with closing(Database(path)) as database:
        Story(database, today or date.today()).tell()  # noqa: DTZ011 - the day of this computer
