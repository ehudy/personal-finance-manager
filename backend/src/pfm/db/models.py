"""The tables as Python classes. The migrations create them, and a test compares the two.

Checks, triggers and the view are only in the migrations. The database enforces them anyway.
"""

from datetime import date
from typing import Any, ClassVar, Literal

from sqlalchemy import (
    Computed,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from pfm.clock import now

AccountClass = Literal["asset", "liability"]
Behavior = Literal["standard", "investment", "valued"]
CategoryKind = Literal["income", "expense"]
SecurityType = Literal["stock", "bond", "etf", "mutual_fund", "other"]
StatementStatus = Literal["in_progress", "completed", "needs_review"]
Unit = Literal["day", "week", "month", "year"]
ScheduleStatus = Literal["active", "paused", "cancelled"]
OccurrenceStatus = Literal["pending", "entered", "skipped"]
BudgetUnit = Literal["month", "quarter", "year"]


class Flag(TypeDecorator[bool]):
    """True or False, stored as 1 or 0."""

    impl = Integer
    cache_ok = True

    def process_bind_param(self, value: bool | None, dialect: Any) -> int | None:
        return None if value is None else int(value)

    def process_result_value(self, value: Any, dialect: Any) -> bool | None:
        return None if value is None else bool(value)


class DateText(TypeDecorator[date]):
    """A date without a time, stored as text such as 2026-01-05."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: date | None, dialect: Any) -> str | None:
        return None if value is None else value.isoformat()

    def process_result_value(self, value: Any, dialect: Any) -> date | None:
        return None if value is None else date.fromisoformat(value)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {str: Text, bool: Flag, date: DateText}


class DatabaseInfo(Base):
    """One row that says what this database is."""

    __tablename__ = "database_info"

    id: Mapped[int] = mapped_column(primary_key=True)
    database_uuid: Mapped[str]
    environment: Mapped[str]
    last_app_version: Mapped[str]
    created_at: Mapped[str]


class AppSetting(Base):
    """Preferences of the user. They are part of every backup."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(primary_key=True)
    value_json: Mapped[str]
    updated_at: Mapped[str]


class Currency(Base):
    __tablename__ = "currencies"

    code: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    symbol: Mapped[str]
    minor_digits: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(default=0)


class LedgerAccount(Base):
    """Everything that can receive a posting. Only pfm.ledger creates these."""

    __tablename__ = "ledger_accounts"
    __table_args__ = (
        UniqueConstraint("system_code", name="uq_ledger_accounts_system_code"),
        UniqueConstraint("id", "currency_code", name="uq_ledger_accounts_id_currency"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ledger_class: Mapped[str]
    role: Mapped[str]
    currency_code: Mapped[str | None] = mapped_column(ForeignKey("currencies.code", name="fk_ledger_accounts_currency"))
    system_code: Mapped[str | None]
    created_at: Mapped[str] = mapped_column(default=now)


class Editable:
    """What every entity has that the user edits in a form."""

    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[str] = mapped_column(default=now)
    updated_at: Mapped[str] = mapped_column(default=now)


class AccountType(Editable, Base):
    __tablename__ = "account_types"
    __table_args__ = (UniqueConstraint("name", name="uq_account_types_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    ledger_class: Mapped[AccountClass] = mapped_column(Text)
    behavior: Mapped[Behavior] = mapped_column(Text)
    counts_as_cash: Mapped[bool] = mapped_column(default=False)
    is_system: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(default=0)


class AccountSubtype(Editable, Base):
    __tablename__ = "account_subtypes"
    __table_args__ = (
        UniqueConstraint("account_type_id", "name", name="uq_account_subtypes_name"),
        UniqueConstraint("id", "account_type_id", name="uq_account_subtypes_id_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_type_id: Mapped[int] = mapped_column(ForeignKey("account_types.id", name="fk_account_subtypes_type"))
    name: Mapped[str]
    is_active: Mapped[bool] = mapped_column(default=True)


class Account(Editable, Base):
    """The opening date and balance are in the transaction `opening_transaction_id`."""

    __tablename__ = "accounts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_subtype_id", "account_type_id"],
            ["account_subtypes.id", "account_subtypes.account_type_id"],
            name="fk_accounts_subtype",
        ),
        ForeignKeyConstraint(
            ["ledger_account_id", "currency_code"],
            ["ledger_accounts.id", "ledger_accounts.currency_code"],
            name="fk_accounts_ledger",
        ),
        UniqueConstraint("name", name="uq_accounts_name"),
        UniqueConstraint("ledger_account_id", name="uq_accounts_ledger"),
        UniqueConstraint("opening_transaction_id", name="uq_accounts_opening"),
        UniqueConstraint("holdings_ledger_id", name="uq_accounts_holdings"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    account_type_id: Mapped[int] = mapped_column(ForeignKey("account_types.id", name="fk_accounts_type"))
    account_subtype_id: Mapped[int | None]
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code", name="fk_accounts_currency"))
    institution: Mapped[str | None]
    reference: Mapped[str | None]
    comments: Mapped[str | None]
    is_archived: Mapped[bool] = mapped_column(default=False)
    is_favorite: Mapped[bool] = mapped_column(default=False)
    ledger_account_id: Mapped[int]
    opening_transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", name="fk_accounts_opening"))
    holdings_ledger_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger_accounts.id", name="fk_accounts_holdings")
    )
    cash_mode: Mapped[str | None]
    linked_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", name="fk_accounts_linked"))
    cost_method: Mapped[str | None]


class Category(Editable, Base):
    """The unique name within a level is an index that only the migration describes."""

    __tablename__ = "categories"
    __table_args__ = (
        ForeignKeyConstraint(
            ["parent_id", "parent_level", "kind"],
            ["categories.id", "categories.level", "categories.kind"],
            name="fk_categories_parent",
        ),
        UniqueConstraint("ledger_account_id", name="uq_categories_ledger"),
        UniqueConstraint("id", "level", "kind", name="uq_categories_id_level_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[int]
    parent_id: Mapped[int | None]
    parent_level: Mapped[int | None] = mapped_column(Computed("level - 1", persisted=True))
    kind: Mapped[CategoryKind] = mapped_column(Text)
    name: Mapped[str]
    is_active: Mapped[bool] = mapped_column(default=True)
    ledger_account_id: Mapped[int] = mapped_column(ForeignKey("ledger_accounts.id", name="fk_categories_ledger"))


class Payee(Editable, Base):
    __tablename__ = "payees"
    __table_args__ = (UniqueConstraint("normalized_name", name="uq_payees_normalized"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    normalized_name: Mapped[str]
    is_active: Mapped[bool] = mapped_column(default=True)


class PayeeAlias(Base):
    """Another name that leads to the payee, for example of one that was merged into it."""

    __tablename__ = "payee_aliases"
    __table_args__ = (UniqueConstraint("normalized_alias", name="uq_payee_aliases_alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    payee_id: Mapped[int] = mapped_column(ForeignKey("payees.id", name="fk_payee_aliases_payee", ondelete="CASCADE"))
    alias: Mapped[str]
    normalized_alias: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)


class Transaction(Editable, Base):
    """Only pfm.ledger writes this table and the next one."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_transactions_request"),
        Index("ix_transactions_order", "txn_date", "day_seq", "id"),
        Index("ix_transactions_payee", "payee_id", "txn_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    txn_date: Mapped[date]
    day_seq: Mapped[int] = mapped_column(default=0)
    reference: Mapped[str | None]
    payee_id: Mapped[int | None] = mapped_column(ForeignKey("payees.id", name="fk_transactions_payee"))
    memo: Mapped[str | None]
    original_currency: Mapped[str | None] = mapped_column(
        ForeignKey("currencies.code", name="fk_transactions_original")
    )
    original_amount_minor: Mapped[int | None]
    is_posted: Mapped[bool] = mapped_column(default=False)
    request_id: Mapped[str]
    deleted_at: Mapped[str | None]

    postings: Mapped[list[Posting]] = relationship(
        order_by="Posting.line_no", cascade="all, delete-orphan", passive_deletes=True
    )
    rates: Mapped[list[TransactionRate]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


Index("ix_transactions_deleted", Transaction.deleted_at, sqlite_where=Transaction.deleted_at.is_not(None))


class Posting(Base):
    """One amount on one ledger account. Debit is positive, credit is negative."""

    __tablename__ = "postings"
    __table_args__ = (
        UniqueConstraint("transaction_id", "line_no", name="uq_postings_line"),
        Index(
            "ix_postings_ledger", "ledger_account_id", "transaction_id", "line_no", "amount_minor", "base_amount_minor"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", name="fk_postings_transaction", ondelete="CASCADE")
    )
    line_no: Mapped[int]
    ledger_account_id: Mapped[int] = mapped_column(ForeignKey("ledger_accounts.id", name="fk_postings_ledger"))
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code", name="fk_postings_currency"))
    amount_minor: Mapped[int]
    base_amount_minor: Mapped[int | None]
    memo: Mapped[str | None]
    clear_status: Mapped[str] = mapped_column(default="none")


class ExchangeRate(Base):
    """How much of `to_currency` one unit of `from_currency` cost. The two have a fixed order (pfm.currencies)."""

    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("from_currency", "to_currency", "rate_date", name="uq_exchange_rates_pair_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    from_currency: Mapped[str] = mapped_column(ForeignKey("currencies.code", name="fk_exchange_rates_from"))
    to_currency: Mapped[str] = mapped_column(ForeignKey("currencies.code", name="fk_exchange_rates_to"))
    rate_date: Mapped[date]
    rate_e10: Mapped[int]
    source: Mapped[str]
    retrieved_at: Mapped[str] = mapped_column(default=now, onupdate=now)


class TransactionRate(Base):
    """A rate that a transaction really used. It stays, whatever happens to the stored rates."""

    __tablename__ = "transaction_rates"

    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", name="fk_transaction_rates_transaction", ondelete="CASCADE"), primary_key=True
    )
    from_currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", name="fk_transaction_rates_from"), primary_key=True
    )
    to_currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", name="fk_transaction_rates_to"), primary_key=True
    )
    rate_e10: Mapped[int]
    rate_date: Mapped[date]
    source: Mapped[str]


class RegisterPreference(Base):
    """How the user has arranged the columns of an account."""

    __tablename__ = "register_preferences"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", name="fk_register_preferences_account", ondelete="CASCADE"), primary_key=True
    )
    layout_json: Mapped[str]
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)


class Draft(Base):
    """What was typed into a register but not saved yet."""

    __tablename__ = "drafts"

    id: Mapped[str] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", name="fk_drafts_account", ondelete="CASCADE"))
    transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id", name="fk_drafts_transaction", ondelete="CASCADE")
    )
    content_json: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)


class Security(Editable, Base):
    """A share, bond or fund. Its prices are quoted in its currency, or in hundredths of it: see `quote_divisor`."""

    __tablename__ = "securities"
    __table_args__ = (UniqueConstraint("name", name="uq_securities_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    symbol: Mapped[str | None]
    exchange: Mapped[str | None]
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code", name="fk_securities_currency"))
    security_type: Mapped[SecurityType] = mapped_column(Text)
    quote_divisor: Mapped[int] = mapped_column(default=1)
    notes: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(default=True)
    whole_shares_only: Mapped[bool] = mapped_column(default=False)  # fractions cannot be bought


class SecurityTransaction(Base):
    """What the user typed about an investment transaction. All amounts are in the currency of the security.

    Only `fee_minor` is in the currency of the account that pays it: `commission_minor` is what it is worth.
    The transaction itself, its postings and its lots follow from this.
    """

    __tablename__ = "security_transactions"
    __table_args__ = (
        Index("ix_security_transactions_holding", "account_id", "security_id"),
        Index("ix_security_transactions_security", "security_id"),
    )

    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", name="fk_security_transactions_transaction", ondelete="CASCADE"),
        primary_key=True,
    )
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", name="fk_security_transactions_account")
    )  # None for a split, which applies to every account that holds the security
    security_id: Mapped[int | None] = mapped_column(
        ForeignKey("securities.id", name="fk_security_transactions_security")
    )  # None for interest and fees of the whole account
    to_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", name="fk_security_transactions_to"))
    quantity_e8: Mapped[int | None]
    price_e8: Mapped[int | None]  # as quoted
    gross_minor: Mapped[int | None]  # before commission and tax
    commission_minor: Mapped[int] = mapped_column(default=0)
    tax_withheld_minor: Mapped[int] = mapped_column(default=0)
    cost_method: Mapped[str | None]
    acquired_on: Mapped[date | None]  # of shares added without cash
    split_new: Mapped[int | None]
    split_old: Mapped[int | None]
    fee_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", name="fk_security_transactions_fee"))
    fee_minor: Mapped[int | None]


class SecurityLot(Base):
    """One purchase. What is left of it is the sum of its movements."""

    __tablename__ = "security_lots"
    __table_args__ = (
        Index("ix_security_lots_holding", "account_id", "security_id", "acquired_on"),
        Index("ix_security_lots_security", "security_id"),
        Index("ix_security_lots_source", "source_lot_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", name="fk_security_lots_account"))
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id", name="fk_security_lots_security"))
    acquired_on: Mapped[date]
    opened_by_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", name="fk_security_lots_opened_by", ondelete="CASCADE")
    )
    source_lot_id: Mapped[int | None] = mapped_column(
        ForeignKey("security_lots.id", name="fk_security_lots_source", ondelete="CASCADE")
    )


class LotMovement(Base):
    """A change of the quantity and cost of a lot. Those of a sale say which shares were sold."""

    __tablename__ = "lot_movements"
    __table_args__ = (
        Index("ix_lot_movements_lot", "lot_id"),
        Index("ix_lot_movements_transaction", "transaction_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lot_id: Mapped[int] = mapped_column(ForeignKey("security_lots.id", name="fk_lot_movements_lot", ondelete="CASCADE"))
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", name="fk_lot_movements_transaction", ondelete="CASCADE")
    )
    kind: Mapped[str]
    quantity_e8: Mapped[int]
    cost_minor: Mapped[int]
    proceeds_minor: Mapped[int | None]


class SecurityPrice(Base):
    __tablename__ = "security_prices"
    __table_args__ = (UniqueConstraint("security_id", "price_date", name="uq_security_prices_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    security_id: Mapped[int] = mapped_column(
        ForeignKey("securities.id", name="fk_security_prices_security", ondelete="CASCADE")
    )
    price_date: Mapped[date]
    price_e8: Mapped[int]
    source: Mapped[str]
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)


class AssetValuation(Base):
    """What an account was worth at the end of a day. Its transaction contains the growth that follows from it."""

    __tablename__ = "asset_valuations"
    __table_args__ = (Index("ix_asset_valuations_account", "account_id"),)

    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", name="fk_asset_valuations_transaction", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", name="fk_asset_valuations_account"))
    value_minor: Mapped[int]


class Reconciliation(Base):
    """A statement of an account, and whether the entries of the account agree with it."""

    __tablename__ = "reconciliations"
    __table_args__ = (Index("ix_reconciliations_account", "account_id", "statement_end"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", name="fk_reconciliations_account"))
    statement_start: Mapped[date]
    statement_end: Mapped[date]
    opening_balance_minor: Mapped[int]
    closing_balance_minor: Mapped[int]
    status: Mapped[StatementStatus] = mapped_column(Text, default="in_progress")
    difference_minor: Mapped[int | None]  # when it was completed
    difference_note: Mapped[str | None]
    completed_at: Mapped[str | None]
    created_at: Mapped[str] = mapped_column(default=now)
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)
    # The entry that balances what was missing, if the user wanted one.
    adjustment_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id", name="fk_reconciliations_adjustment", ondelete="SET NULL")
    )


Index(
    "uq_reconciliations_one_open", Reconciliation.account_id, unique=True,
    sqlite_where=Reconciliation.status == "in_progress",
)  # fmt: skip
Index(
    "uq_reconciliations_adjustment", Reconciliation.adjustment_id, unique=True,
    sqlite_where=Reconciliation.adjustment_id.is_not(None),
)  # fmt: skip


class ReconciliationItem(Base):
    """An entry as it was when its statement was completed. Without a posting, the entry no longer exists."""

    __tablename__ = "reconciliation_items"
    __table_args__ = (
        UniqueConstraint("posting_id", name="uq_reconciliation_items_posting"),
        Index("ix_reconciliation_items_reconciliation", "reconciliation_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reconciliation_id: Mapped[int] = mapped_column(
        ForeignKey("reconciliations.id", name="fk_reconciliation_items_reconciliation", ondelete="CASCADE")
    )
    posting_id: Mapped[int | None] = mapped_column(
        ForeignKey("postings.id", name="fk_reconciliation_items_posting", ondelete="SET NULL")
    )
    amount_minor: Mapped[int]
    txn_date: Mapped[date]
    description: Mapped[str]


class ImportMapping(Base):
    """Which column of a bank's file means what, saved under a name for the next file."""

    __tablename__ = "import_mappings"
    __table_args__ = (UniqueConstraint("name", name="uq_import_mappings_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    config_json: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)


class ImportBatch(Base):
    """A file that was read."""

    __tablename__ = "import_batches"
    __table_args__ = (Index("ix_import_batches_file", "file_sha256"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    purpose: Mapped[str]
    file_format: Mapped[str]
    file_name: Mapped[str]
    file_sha256: Mapped[str]
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", name="fk_import_batches_account"))
    reconciliation_id: Mapped[int | None] = mapped_column(
        ForeignKey("reconciliations.id", name="fk_import_batches_reconciliation", ondelete="SET NULL")
    )
    mapping_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_mappings.id", name="fk_import_batches_mapping", ondelete="SET NULL")
    )
    status: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)
    committed_at: Mapped[str | None]
    report_json: Mapped[str | None]


class ImportRow(Base):
    """A row of such a file: exactly as it was, what it means, and the entry that belongs to it."""

    __tablename__ = "import_rows"
    __table_args__ = (
        UniqueConstraint("batch_id", "row_no", name="uq_import_rows_row"),
        Index("ix_import_rows_fingerprint", "fingerprint"),
        Index("ix_import_rows_posting", "posting_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("import_batches.id", name="fk_import_rows_batch", ondelete="CASCADE")
    )
    row_no: Mapped[int]
    raw_json: Mapped[str]
    txn_date: Mapped[date | None]
    amount_minor: Mapped[int | None]
    currency_code: Mapped[str | None] = mapped_column(ForeignKey("currencies.code", name="fk_import_rows_currency"))
    reference: Mapped[str | None]
    description: Mapped[str | None]
    fingerprint: Mapped[str | None]
    status: Mapped[str]
    error_text: Mapped[str | None]
    posting_id: Mapped[int | None] = mapped_column(
        ForeignKey("postings.id", name="fk_import_rows_posting", ondelete="SET NULL")
    )


class Schedule(Editable, Base):
    """An entry that comes again. How it looks is said in the same way as an entry is typed into a register."""

    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", name="fk_schedules_account"))
    payee_id: Mapped[int | None] = mapped_column(ForeignKey("payees.id", name="fk_schedules_payee"))
    reference: Mapped[str | None]
    memo: Mapped[str | None]
    amount_minor: Mapped[int]
    is_variable: Mapped[bool]
    is_automatic: Mapped[bool]
    frequency_unit: Mapped[Unit] = mapped_column(Text)
    frequency_interval: Mapped[int]
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    max_occurrences: Mapped[int | None]
    remind_days: Mapped[int] = mapped_column(default=3)
    status: Mapped[ScheduleStatus] = mapped_column(Text, default="active")
    processed_until: Mapped[date]  # every date up to this day has a record, or came before the schedule

    lines: Mapped[list[ScheduleLine]] = relationship(
        order_by="ScheduleLine.line_no", cascade="all, delete-orphan", passive_deletes=True
    )


class ScheduleLine(Base):
    """Where the money of a recurring transaction goes: a category or another account."""

    __tablename__ = "schedule_lines"
    __table_args__ = (UniqueConstraint("schedule_id", "line_no", name="uq_schedule_lines_line"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int] = mapped_column(
        ForeignKey("schedules.id", name="fk_schedule_lines_schedule", ondelete="CASCADE")
    )
    line_no: Mapped[int]
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", name="fk_schedule_lines_category"))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", name="fk_schedule_lines_account"))
    amount_minor: Mapped[int]
    other_amount_minor: Mapped[int | None]
    memo: Mapped[str | None]


class ScheduleOccurrence(Base):
    """One date of a recurring transaction, since something happened to it. A pair of schedule and date is unique."""

    __tablename__ = "schedule_occurrences"
    __table_args__ = (
        UniqueConstraint("schedule_id", "due_date", name="uq_schedule_occurrences_due"),
        UniqueConstraint("transaction_id", name="uq_schedule_occurrences_transaction"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int] = mapped_column(
        ForeignKey("schedules.id", name="fk_schedule_occurrences_schedule", ondelete="CASCADE")
    )
    due_date: Mapped[date]
    status: Mapped[OccurrenceStatus] = mapped_column(Text, default="pending")
    # What the user has changed on this date only. An empty text means: no comment.
    moved_to: Mapped[date | None]
    amount_minor: Mapped[int | None]
    memo: Mapped[str | None]
    transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id", name="fk_schedule_occurrences_transaction", ondelete="SET NULL")
    )
    problem: Mapped[str | None]
    is_unseen: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[str | None]


Index(
    "ix_schedule_occurrences_pending", ScheduleOccurrence.due_date, sqlite_where=ScheduleOccurrence.status == "pending"
)


class Budget(Editable, Base):
    """The plan for one year. Its amounts are in the currency that was the base currency then."""

    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("budget_year", name="uq_budgets_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_year: Mapped[int]
    currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code", name="fk_budgets_currency"))
    alert_percent: Mapped[int] = mapped_column(default=90)

    lines: Mapped[list[BudgetLine]] = relationship(
        order_by="BudgetLine.id", cascade="all, delete-orphan", passive_deletes=True
    )


class BudgetLine(Editable, Base):
    """How much may be spent on a category with its subcategories. Without a category, it is for all expenses.

    That each category has one budget in a year is a unique index that only the migration describes.
    """

    __tablename__ = "budget_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id", name="fk_budget_lines_budget", ondelete="CASCADE"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", name="fk_budget_lines_category"))
    period_unit: Mapped[BudgetUnit] = mapped_column(Text)
    carry_forward: Mapped[bool] = mapped_column(default=False)

    amounts: Mapped[list[BudgetAmount]] = relationship(
        order_by="BudgetAmount.period_no", cascade="all, delete-orphan", passive_deletes=True
    )


class BudgetAmount(Base):
    """The amount for one period: a month from 1 to 12, a quarter from 1 to 4, or the year."""

    __tablename__ = "budget_amounts"

    budget_line_id: Mapped[int] = mapped_column(
        ForeignKey("budget_lines.id", name="fk_budget_amounts_line", ondelete="CASCADE"), primary_key=True
    )
    period_no: Mapped[int] = mapped_column(primary_key=True)
    amount_minor: Mapped[int]


class Backup(Base):
    """A backup that was made and checked. The file itself is wherever the user keeps it."""

    __tablename__ = "backup_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    file_name: Mapped[str]
    size_bytes: Mapped[int]
    sha256: Mapped[str]
    app_version: Mapped[str]
    schema_version: Mapped[str]
    last_transaction_id: Mapped[int]
    created_at: Mapped[str]
