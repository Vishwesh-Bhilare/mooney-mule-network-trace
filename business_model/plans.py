"""TRACE business model: two delivery modes, chosen by a bank's monthly transaction volume.

  Mode 1  API access           (> API_THRESHOLD_TX_PER_MONTH tx/month)   -- ROADMAP, not built yet
  Mode 2  Masked report        (<= API_THRESHOLD_TX_PER_MONTH tx/month)  -- built: see masking_line/

Mode 2: the bank masks its own data inside its perimeter (masking_line), sends only the masked
file, and gets a report back that only the bank can un-mask.

All prices are INDICATIVE hypotheses to validate with customers (not market-verified rates).
Pure functions, no I/O, no third-party imports: safe to import from the bank-side masking tool,
the backend and tests.
"""
from __future__ import annotations

from dataclasses import dataclass

MODE_API = "api"
MODE_MASKED_REPORT = "masked_report"
IMPLEMENTED_MODES = (MODE_MASKED_REPORT,)

# Strictly MORE than this many transactions per month -> the bank gets API-key access.
# Chosen to equal what one report job can process (see MAX_ROWS_PER_REPORT): below it, a bank's
# whole month fits in one dataset; above it, shipping files stops being practical and
# continuous monitoring through an API is the right shape.
API_THRESHOLD_TX_PER_MONTH = 500_000
MAX_ROWS_PER_REPORT = 500_000          # engine capacity per masked dataset (one report job)


@dataclass(frozen=True)
class Band:
    name: str
    max_rows: int
    price_inr: int


# Mode 2: price per report, by number of transactions in the masked dataset.
REPORT_BANDS = (
    Band("S", 100_000, 25_000),
    Band("M", 250_000, 60_000),
    Band("L", 500_000, 110_000),
)
ONBOARDING_FEE_INR = 50_000            # masking-tool install, vault key setup, security review (one-time)
ANNUAL_PLAN_REPORTS = 12               # one report per month, prepaid
ANNUAL_PLAN_DISCOUNT = 0.20            # onboarding fee waived on the annual plan

# Mode 1 (roadmap): indicative only.
API_PLATFORM_FEE_INR = 12_00_000       # per year; includes API key + included seats
API_INCLUDED_SEATS = 5
API_EXTRA_SEAT_INR = 1_50_000          # per analyst seat per year
API_INCLUDED_TX_PER_MONTH = 1_00_00_000  # 1 crore; above this is negotiated


def inr(amount: float) -> str:
    """Format with Indian digit grouping: 1200000 -> '₹12,00,000'."""
    n = int(round(amount))
    sign, s = ("-" if n < 0 else ""), str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return f"{sign}₹{s}"


def recommend_mode(monthly_transactions: int) -> str:
    """The routing rule: strictly more than the threshold -> API, otherwise masked report."""
    if monthly_transactions < 0:
        raise ValueError("monthly_transactions must be >= 0")
    return MODE_API if monthly_transactions > API_THRESHOLD_TX_PER_MONTH else MODE_MASKED_REPORT


def band_for(rows: int) -> Band:
    if rows <= 0:
        raise ValueError("rows must be > 0")
    for b in REPORT_BANDS:
        if rows <= b.max_rows:
            return b
    raise ValueError(
        f"{rows:,} rows exceeds the {MAX_ROWS_PER_REPORT:,}-row limit of one report job; "
        "split the data into slices (e.g. by week) or use API access when it is available")


def quote_report(rows: int) -> dict:
    """Price of one masked report for a dataset of `rows` transactions."""
    b = band_for(rows)
    return {"mode": MODE_MASKED_REPORT, "rows": int(rows), "band": b.name,
            "band_max_rows": b.max_rows, "price_inr": b.price_inr, "price": inr(b.price_inr),
            "indicative": True}


def quote_annual(typical_rows_per_report: int) -> dict:
    """Prepaid annual plan: 12 monthly reports at a discount, onboarding waived."""
    b = band_for(typical_rows_per_report)
    list_price = b.price_inr * ANNUAL_PLAN_REPORTS
    price = round(list_price * (1 - ANNUAL_PLAN_DISCOUNT))
    return {"mode": MODE_MASKED_REPORT, "band": b.name, "reports": ANNUAL_PLAN_REPORTS,
            "list_price_inr": list_price, "discount": ANNUAL_PLAN_DISCOUNT,
            "price_inr": price, "price": inr(price),
            "onboarding_fee_inr": 0, "onboarding_fee_waived_inr": ONBOARDING_FEE_INR,
            "indicative": True}


def plan_for(monthly_transactions: int) -> dict:
    """Which mode a bank falls into, what is available today, and what it would cost."""
    mode = recommend_mode(monthly_transactions)
    if mode == MODE_API:
        return {"monthly_transactions": monthly_transactions, "recommended_mode": MODE_API,
                "available_today": MODE_API in IMPLEMENTED_MODES,
                "note": "API access is on the roadmap and not released yet. Until then the bank can "
                        "run masked reports on slices of up to "
                        f"{MAX_ROWS_PER_REPORT:,} transactions.",
                "indicative_price": {"platform_fee_per_year": inr(API_PLATFORM_FEE_INR),
                                     "included_seats": API_INCLUDED_SEATS,
                                     "extra_seat_per_year": inr(API_EXTRA_SEAT_INR),
                                     "included_tx_per_month": API_INCLUDED_TX_PER_MONTH}}
    return {"monthly_transactions": monthly_transactions, "recommended_mode": MODE_MASKED_REPORT,
            "available_today": True, "per_report": quote_report(max(1, monthly_transactions)),
            "annual_plan": quote_annual(max(1, monthly_transactions)),
            "onboarding_fee": inr(ONBOARDING_FEE_INR)}


def describe() -> dict:
    """Machine-readable summary (for the pitch page / a future /api/business endpoint)."""
    return {
        "threshold_tx_per_month": API_THRESHOLD_TX_PER_MONTH,
        "rule": "strictly more than the threshold -> API access; otherwise masked report",
        "modes": {
            MODE_API: {"implemented": MODE_API in IMPLEMENTED_MODES,
                       "platform_fee_inr_per_year": API_PLATFORM_FEE_INR,
                       "included_seats": API_INCLUDED_SEATS,
                       "extra_seat_inr_per_year": API_EXTRA_SEAT_INR},
            MODE_MASKED_REPORT: {"implemented": MODE_MASKED_REPORT in IMPLEMENTED_MODES,
                                 "max_rows_per_report": MAX_ROWS_PER_REPORT,
                                 "bands": [{"name": b.name, "max_rows": b.max_rows, "price_inr": b.price_inr}
                                           for b in REPORT_BANDS],
                                 "onboarding_fee_inr": ONBOARDING_FEE_INR,
                                 "annual_plan": {"reports": ANNUAL_PLAN_REPORTS, "discount": ANNUAL_PLAN_DISCOUNT}},
        },
        "indicative": True,
    }
