# Metric Definitions

## Retained terminal watchlist rows (DATA-038 / UI-044)

- Confirmed terminal watchlist securities remain in both adjustment lists with all price/return/indicator values null. They contribute to the total record count and neither daily up nor daily down count. Other pools keep their existing exclusion rules.
- delist_date is the actual provider listing termination date. Keep the decision publication date separate; an unknown delisting date stays null and displays as unconfirmed. No new price/chart request is required for these retained records.

## Watchlist lifecycle and insufficient history (DATA-037 / OPS-010 / UI-043)

- Refresh listing status before price requests. Confirmed terminal listings are excluded from the effective pool and retain an audit record; the source CSV remains unchanged. ST alone is not terminal.
- If 500 calendar days contain fewer than 252 sessions, retry approximately five years. MA250 still needs 250 real closes and 52-week metrics need 252 real sessions; unavailable metrics are null, never zero or a shorter-window substitute. A year without trades has null YTD.
- Each row records last_trade_date. If earlier than the market session, today_return_pct is null and the row contributes to neither today's up nor down count. The UI displays the actual last date and missing indicators. Publication date and quote date are distinct.
- Reused artifacts preserve their original price timestamps and must pass current trading-date checks; only confirmed terminal exclusions can remove corresponding errors.

## Watchlist since November 26 low (DATA-036 / UI-042; CR-028 / ADR-022)

- Select exactly November 26 within the year of the pipeline's `year_start`. If that session is absent, return null without substituting another session.
- `since_nov26_return_pct = (latest close / baseline low - 1) * 100`, rounded to two decimal places in JSON and one decimal place for display. Per the user's clarification, the base is the session's low, not its close.
- `since_nov26_low` is that baseline session's intraday low, displayed in parentheses with two decimal places, not the minimum over the interval. `since_nov26_date` records the actual baseline session as YYYYMMDD.
- Compute qfq and none independently using the existing respective series. Missing baseline yields null for all three fields; invalid/nonpositive baseline low yields null for both price and return. Never substitute the previous year's November or zero.
- Frontend presents and sorts the Python values; legacy JSON with absent fields displays missing values. Other metrics retain their definitions.

## Active A-share average daily true range (DATA-021)

DATA-021 / DATA-023: `TR_t = max(high_t-low_t, abs(high_t-close_(t-1)), abs(low_t-close_(t-1)))`; `avg_range_60d_pct = mean(100 * TR_t / close_(t-1))` for the latest 60 market sessions. The former active pool's 120-day field uses the same formula over 120 sessions. Normalize each day before averaging, use the same qfq OHLC series, require 61/121 valid records, and include gaps. This is not Wilder ATR divided by today's close, a return standard deviation, or a cumulative gain. Missing history yields null. Amount is unadjusted thousand-RMB divided by 100000 to obtain yi RMB; market cap is ten-thousand-RMB divided by 10000.

CR-012 supersedes the active pool profitability filter (DATA-020): the new smallest-100 page never excludes losses. DATA-023 flags negative attributable net profit in any of the three consecutive disclosed complete annual periods or the latest consolidated cumulative report; zero is not a loss, missing data is unknown, and a known loss remains flagged even when other periods are missing. The original growth pool's DATA-018 profitability filter is unchanged. Historical active pool rules remain in [ACTIVE_POOL.md](ACTIVE_POOL.md).

DATA-023 activity also displays the count of absolute qfq daily returns ≥3% over 60 market sessions and mean unadjusted amount over the same window. Require all latest 61 market sessions, including the preceding close; suspensions/missing sessions yield null activity instead of extending the window backwards. Selection is based solely on unrounded total market cap (ties by code), before financial or price requests. Fixed rank numbers refer to market-cap rank even after search or other sorting.

## Three Profitable Disclosed Annual Reports (DATA-018)

For each stock independently, select the latest disclosed full-year consolidated cumulative report as of the Beijing generation date. Use that year and the two preceding consecutive calendar years. All three `n_income_attr_p` values must be finite and strictly positive. Select each period's latest disclosed revision before checking its value; never skip a loss, zero, missing value or missing intermediate year to find an older profitable window. The current calendar year is not a complete year. Keep the separate latest cumulative report requirement (`net_profit >= 0`).

Per-row JSON fields: `annual_periods` (three ascending December 31 dates), `annual_ann_dates`, and `annual_net_profit`. `filters.annual_period_rule` identifies the per-stock selection rule; there is no shared `filters.annual_periods`. Example: in March 2027, one stock may still use 2023–2025 while a stock with its 2026 annual report disclosed uses 2024–2026.

## Five-year History Preview (DATA-014)

DATA-015 extends the same calculations to the homepage watchlist in both `qfq` and `none` modes. Each asset stores its adjustment mode and dashboard trade date; the preview follows the active homepage adjustment. The homepage `trade_date` is the latest actual bar date returned by the data pipeline, distinct from its Beijing generation timestamp. Historical latest close must agree with the matching dashboard row to within 0.011 yuan before export.

- Source: Tushare `pro_bar`, daily `qfq`, ending at the Growth dashboard trade date; start is five calendar years earlier.
- OHLC prices share the same adjustment anchor. Volume is unadjusted reported `vol`, in lots (手).
- Weekly bars group Monday-Friday sessions: first open, maximum high, minimum low, last close, summed volume; the timestamp is the first actual trading day of each week. The last week may be incomplete.
- History range position: `(latest close - minimum low) / (maximum high - minimum low) * 100`; null for a flat range.
- Distance from history high: `(latest close / maximum high - 1) * 100`.
- Short histories display their actual start; do not fabricate missing bars. These metrics use the available five-year window and do not replace the dashboard's 252-trading-day metrics.
- The daily chart shows the preceding calendar year; the headline range metrics remain based on the available five-year history.

This document defines the stock metrics written into `dashboard.json` by `scripts/generate_dashboard.py`.

All price metrics in `dashboard.json` must be calculated independently for each adjustment mode:

- `qfq`: use only the `qfq` price series and derived values.
- `none`: use only the non-adjusted price series and derived values.

Do not mix rows, reference values, or rolling windows across adjustment modes.

## Growth Market Pool: Total Market Capitalization

- Output: `public/data/growth-market-dashboard.json`, generated by `scripts/generate_growth_market_dashboard.py`.
- Display name: 总市值; JSON field: `total_market_cap_yi`; filter metadata: `total_market_cap_lt_yi`.
- Source: Tushare `daily_basic.total_mv`, in ten-thousand CNY; divide by `10000` to obtain hundred-million CNY (亿元). See [Tushare daily indicators](https://tushare.pro/document/2?doc_id=32).
- Use the recorded trade date's total market capitalization directly, independently of the adjusted historical prices used for MA250 and 52-week metrics.
- Eligibility: finite, positive total capitalization strictly below `25` 亿元 (CR-004), evaluated at full precision. Round only for display.
- Missing or invalid totals must not fall back to circulating capitalization, zero, or a calculation using adjusted prices.
- Sort the generated rows and frontend search results by total capitalization ascending, then stock code ascending for ties.
- This replaces the previous circulating-capitalization filter under CR-003 / DATA-012 / UI-014. The 52-week price formulas below are unchanged.

### Growth-market financial eligibility (CR-005 / DATA-013 / UI-015)

- The three complete calendar years before the Beijing generation year must each have finite `income.n_income_attr_p > 0` (2023–2025 when generated in 2026). Missing years do not pass; no rounding before comparison.
- The most recent disclosed reporting period must have finite `n_income_attr_p >= 0`. This is consolidated year-to-date profit, not a standalone quarter, forecast or earnings express report.
- From the income response, retain consolidated cumulative types 1/4, exclude other types, and exclude disclosures after `filters.financial_as_of` (Beijing generation date). Use `f_ann_date`, falling back to `ann_date` when unavailable.
- For each period select the latest disclosure, then updated version (`update_flag`) and adjusted type as same-day tie breakers. Select the latest period before checking profit: a loss or missing value must not cause fallback to an older profitable report.
- Store three annual values in `annual_net_profit` and the latest period, disclosure date and profit (yuan) in `latest_report`. Count annual eligibility and latest-report eligibility separately.
- Source: [Tushare income documentation](https://tushare.pro/document/2?doc_id=33). Data availability depends on Tushare's ingestion of published statements.

## Today Return

- Display name: Today Return
- JSON field name: `today_return_pct`
- Financial definition: The percentage change from the previous trading day's close to the latest close.
- Formula: `(latest close / previous trading day's close - 1) * 100`
- Required input columns: `trade_date`, `close`, `pct_chg` if available
- Adjustment behavior: Calculate separately for `qfq` and `none` using that adjustment's own latest row and previous trading row.
- Edge cases:
  - If Tushare `pct_chg` is present and reliable for the latest row, it may be used directly.
  - Fallback: if `pct_chg` is missing, compute from the latest close and previous trading day's close.
  - If neither `pct_chg` nor a previous trading row is available, the metric cannot be computed.
  - Round to 2 decimals.

## Distance to MA250

- Display name: Distance to MA250
- JSON field name: `distance_ma250_pct`
- Financial definition: The percentage distance between the latest close and the 250-trading-day moving average.
- Formula: `(latest close / MA250 - 1) * 100`
- Required input columns: `trade_date`, `close`
- Adjustment behavior: Calculate separately for `qfq` and `none` using that adjustment's own trailing 250 trading rows.
- Edge cases:
  - `MA250` is the arithmetic average of `close` over the latest 250 trading rows.
  - If fewer than 250 trading rows are available, the metric cannot be computed.
  - If `MA250` is zero, the metric cannot be computed.
  - Round to 2 decimals.

## YTD Return

- Display name: YTD Return
- JSON field name: `ytd_return_pct`
- Financial definition: The percentage return from the first available trading close in the current calendar year to the latest close.
- Formula: `(latest close / first close of the current calendar year - 1) * 100`
- Required input columns: `trade_date`, `close`
- Adjustment behavior: Calculate separately for `qfq` and `none` using that adjustment's own current-year trading rows.
- Edge cases:
  - Use the first available trading day in the current year, not January 1 unless it is a trading day.
  - If there are no trading rows in the current calendar year, the metric cannot be computed.
  - If the year-start close is zero, the metric cannot be computed.
  - Round to 2 decimals.

## Distance to 52 Week High

- Display name: Distance to 52 Week High
- JSON field name: `distance_52w_high_pct`
- Financial definition: The percentage distance from the latest close to the highest intraday high reached during the latest 252 trading rows.
- Formula: `(latest close / max(high over latest 252 trading rows) - 1) * 100`
- Required input columns: `trade_date`, `close`, `high`
- Adjustment behavior: Calculate separately for `qfq` and `none` using that adjustment's own latest 252 trading rows.
- Edge cases:
  - Use the `high` column, not `close`.
  - Use the latest 252 trading rows, not full history.
  - This value should usually be `<= 0`.
  - If fewer than 252 trading rows are available, the metric cannot be computed.
  - If the 52-week high is zero, the metric cannot be computed.
  - Round to 2 decimals.

## Distance to 52 Week Low

- Display name: Distance to 52 Week Low
- JSON field name: `distance_52w_low_pct`
- Financial definition: The percentage distance from the latest close to the lowest intraday low reached during the latest 252 trading rows.
- Formula: `(latest close / min(low over latest 252 trading rows) - 1) * 100`
- Required input columns: `trade_date`, `close`, `low`
- Adjustment behavior: Calculate separately for `qfq` and `none` using that adjustment's own latest 252 trading rows.
- Edge cases:
  - Use the `low` column, not `close`.
  - Use the latest 252 trading rows, not full history.
  - This value should usually be `>= 0`.
  - If fewer than 252 trading rows are available, the metric cannot be computed.
  - If the 52-week low is zero, the metric cannot be computed.
  - Round to 2 decimals.

## Position Within 52 Week Range

- Display name: Position Within 52 Week Range
- JSON field name: `position_52w_pct`
- Financial definition: The latest close's linear price position between the lowest intraday low and highest intraday high over the latest 252 trading rows.
- Formula: `(latest close - 52-week low) / (52-week high - 52-week low) * 100`
- Required input columns: `trade_date`, `close`, `high`, `low`
- Adjustment behavior: Calculate separately for `qfq` and `none` using that adjustment's own latest 252 trading rows.
- Edge cases:
  - The 52-week high is `max(high)` and the 52-week low is `min(low)` over the same latest 252 rows.
  - `0%` represents the low end and `100%` represents the high end of the price range; this is not elapsed-time progress or historical path progress.
  - If fewer than 252 trading rows are available, the metric cannot be computed.
  - If the 52-week high equals the 52-week low, the metric cannot be computed.
  - Round to 2 decimals.
