"""The accounting rules that must always hold: docs/ACCOUNTING_RULES.md, section 14.

The database already refuses most violations while saving. This check finds what may have gone wrong anyway.
"""

import sqlite3

# Each query finds the record numbers of violations.
_RULES = {
    "transaction {} does not add up to zero in every currency": """
        SELECT DISTINCT transaction_id FROM (
          SELECT transaction_id FROM postings GROUP BY transaction_id, currency_code HAVING sum(amount_minor) <> 0)""",
    "the base values of transaction {} do not add up to zero": """
        SELECT DISTINCT transaction_id FROM (
          SELECT transaction_id FROM postings GROUP BY transaction_id, currency_code
          HAVING count(*) = count(base_amount_minor) AND sum(base_amount_minor) <> 0)""",
    "the currency exchange in transaction {} is incomplete": """
        SELECT transaction_id FROM postings p JOIN ledger_accounts l ON l.id = p.ledger_account_id
        WHERE l.system_code = 'currency_exchange' GROUP BY transaction_id HAVING count(*) % 2 <> 0""",
    "transaction {} has another currency than its account": """
        SELECT DISTINCT p.transaction_id FROM postings p JOIN ledger_accounts l ON l.id = p.ledger_account_id
        WHERE l.currency_code <> p.currency_code""",
    "transaction {} is unfinished": "SELECT id FROM transactions WHERE is_posted = 0",
    "transaction {} has fewer than two lines": """
        SELECT id FROM transactions t WHERE kind <> 'split'
          AND (SELECT count(*) FROM postings WHERE transaction_id = t.id) < 2""",
    "account {} has no proper opening balance": """
        SELECT a.id FROM accounts a JOIN transactions t ON t.id = a.opening_transaction_id
        WHERE t.kind <> 'opening_balance' OR t.deleted_at IS NOT NULL OR 1 <> (
          SELECT count(*) FROM postings WHERE transaction_id = t.id AND ledger_account_id = a.ledger_account_id)""",
    "transaction {} is an opening balance without an account": """
        SELECT id FROM transactions WHERE kind = 'opening_balance'
          AND id NOT IN (SELECT opening_transaction_id FROM accounts)""",
    "an entry of account {} comes before its opening balance": """
        SELECT DISTINCT a.id FROM accounts a
        JOIN transactions o ON o.id = a.opening_transaction_id
        JOIN active_postings p ON p.ledger_account_id IN (a.ledger_account_id, a.holdings_ledger_id)
        WHERE (p.txn_date, p.day_seq, p.transaction_id) < (o.txn_date, o.day_seq, o.id)""",
    "the first line of transaction {} belongs to no account": """
        SELECT id FROM transactions t WHERE kind <> 'split' AND NOT EXISTS (
          SELECT 1 FROM postings p JOIN accounts a ON p.ledger_account_id = a.ledger_account_id
            OR (p.ledger_account_id = a.holdings_ledger_id AND t.kind NOT IN ('ordinary', 'opening_balance'))
          WHERE p.transaction_id = t.id AND p.line_no = 1)""",
    "transaction {} and its details about securities do not fit together": """
        SELECT t.id FROM transactions t LEFT JOIN security_transactions s ON s.transaction_id = t.id
        WHERE (t.kind IN ('ordinary', 'opening_balance', 'valuation')) <> (s.transaction_id IS NULL)""",
    "the purchases in account {} do not have the cost that the ledger says": """
        SELECT DISTINCT account_id FROM (SELECT account_id FROM (
          SELECT a.id AS account_id, p.currency_code AS currency, p.amount_minor AS amount
          FROM accounts a JOIN active_postings p ON p.ledger_account_id = a.holdings_ledger_id
          UNION ALL
          SELECT l.account_id, s.currency_code, -m.cost_minor FROM lot_movements m
          JOIN security_lots l ON l.id = m.lot_id JOIN securities s ON s.id = l.security_id
          JOIN transactions t ON t.id = m.transaction_id WHERE t.deleted_at IS NULL)
        GROUP BY account_id, currency HAVING sum(amount) <> 0)""",
    "purchase {} has fewer shares than were sold": """
        SELECT DISTINCT lot_id FROM (
          SELECT m.lot_id, sum(m.quantity_e8) OVER (
            PARTITION BY m.lot_id ORDER BY t.txn_date, t.kind <> 'split', t.day_seq, t.id, m.id) AS held
          FROM lot_movements m JOIN transactions t ON t.id = m.transaction_id WHERE t.deleted_at IS NULL)
        WHERE held < 0""",
    "purchase {} is sold completely but still has a cost": """
        SELECT m.lot_id FROM lot_movements m JOIN transactions t ON t.id = m.transaction_id
        WHERE t.deleted_at IS NULL GROUP BY m.lot_id HAVING sum(m.quantity_e8) = 0 AND sum(m.cost_minor) <> 0""",
    "valuation {} and its account do not fit together": """
        SELECT t.id FROM transactions t LEFT JOIN asset_valuations v ON v.transaction_id = t.id
        LEFT JOIN accounts a ON a.id = v.account_id LEFT JOIN account_types y ON y.id = a.account_type_id
        WHERE (t.kind = 'valuation') <> (v.transaction_id IS NOT NULL)
          OR (t.kind = 'valuation' AND (y.behavior <> 'valued' OR NOT EXISTS (
            SELECT 1 FROM postings p WHERE p.transaction_id = t.id AND p.line_no = 1
              AND p.ledger_account_id = a.ledger_account_id)))""",
    "an account does not have the value that valuation {} states": """
        SELECT v.transaction_id FROM asset_valuations v JOIN transactions t ON t.id = v.transaction_id
        JOIN accounts a ON a.id = v.account_id
        WHERE t.deleted_at IS NULL AND v.value_minor <> (
          SELECT coalesce(sum(p.amount_minor), 0) FROM active_postings p
          WHERE p.ledger_account_id = a.ledger_account_id AND p.txn_date <= t.txn_date)""",
    "transaction {} is reconciled without a statement, or the opposite": """
        SELECT DISTINCT p.transaction_id FROM postings p LEFT JOIN reconciliation_items i ON i.posting_id = p.id
        WHERE (p.clear_status = 'reconciled') <> (i.id IS NOT NULL)""",
    "statement {} contains an entry of another account": """
        SELECT DISTINCT r.id FROM reconciliations r JOIN reconciliation_items i ON i.reconciliation_id = r.id
        JOIN accounts a ON a.id = r.account_id JOIN postings p ON p.id = i.posting_id
        WHERE r.status = 'in_progress' OR p.ledger_account_id <> a.ledger_account_id""",
    "statement {} is completed, but does not add up": """
        SELECT r.id FROM reconciliations r WHERE r.status = 'completed' AND (
          r.closing_balance_minor - r.opening_balance_minor - r.difference_minor <> (
            SELECT coalesce(sum(amount_minor), 0) FROM reconciliation_items WHERE reconciliation_id = r.id)
          OR EXISTS (
            SELECT 1 FROM reconciliation_items i LEFT JOIN active_postings p ON p.id = i.posting_id
            WHERE i.reconciliation_id = r.id AND (
              p.id IS NULL OR p.amount_minor <> i.amount_minor OR p.txn_date <> i.txn_date)))""",
    "the adjustment of statement {} is not on it": """
        SELECT id FROM reconciliations r WHERE status = 'completed' AND adjustment_id IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM reconciliation_items i JOIN postings p ON p.id = i.posting_id
            WHERE i.reconciliation_id = r.id AND p.transaction_id = r.adjustment_id)""",
    "account {} and its type disagree whether it is a debt": """
        SELECT a.id FROM accounts a
        JOIN account_types t ON t.id = a.account_type_id
        JOIN ledger_accounts l ON l.id = a.ledger_account_id
        WHERE l.ledger_class <> t.ledger_class OR l.role <> 'account'""",
    "account {} and its type disagree whether it contains securities": """
        SELECT a.id FROM accounts a
        JOIN account_types t ON t.id = a.account_type_id
        LEFT JOIN ledger_accounts h ON h.id = a.holdings_ledger_id
        WHERE (t.behavior = 'investment') <> (h.id IS NOT NULL) OR h.role <> 'holdings'""",
    "category {} is connected to the wrong ledger account": """
        SELECT c.id FROM categories c JOIN ledger_accounts l ON l.id = c.ledger_account_id
        WHERE l.ledger_class <> c.kind OR l.role <> 'category'""",
    "ledger account {} belongs to nothing": """
        SELECT id FROM ledger_accounts WHERE role <> 'system'
          AND id NOT IN (SELECT ledger_account_id FROM accounts)
          AND id NOT IN (SELECT holdings_ledger_id FROM accounts WHERE holdings_ledger_id IS NOT NULL)
          AND id NOT IN (SELECT ledger_account_id FROM categories)""",
}


def accounting_problems(connection: sqlite3.Connection) -> list[str]:
    """Violations of the accounting rules. The texts contain record numbers, never names or amounts."""
    return [text.format(row[0]) for text, query in _RULES.items() for row in connection.execute(query).fetchmany(20)]
