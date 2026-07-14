from __future__ import annotations

from collections import defaultdict
import math
from statistics import mean, pstdev
from typing import Any

from quant_research.schemas import BacktestPriceSchema, BacktestResultSchema, FactorValueSchema


class CrossSectionalBacktestEngine:
    def run(
        self,
        *,
        research_id: str,
        factor_name: str,
        forward_return_horizons: list[int],
        group_count: int,
        costs: dict[str, Any],
        factor_values: FactorValueSchema,
        backtest_prices: BacktestPriceSchema,
    ) -> BacktestResultSchema:
        calendar = list(backtest_prices.calendar_dates)
        prices = {
            (row["date"], row["asset_id"]): float(row["close"])
            for row in backtest_prices.rows
            if isinstance(row, dict)
        }
        factors_by_date = _selected_factor_rows(factor_values, factor_name)

        ic_series = []
        rank_ic_series = []
        group_returns = []
        long_short_returns = []
        coverage = []
        turnover = []
        warnings = [
            "Using raw unadjusted daily close prices.",
            "Commission and slippage are recorded in assumptions but not applied to returns.",
            "Trade halts, price limits, liquidity, capacity, and historical index membership reconstruction are not modeled.",
        ]
        portfolios_by_direction: dict[str, list[tuple[str, dict[str, float]]]] = {
            "high_minus_low": [],
            "low_minus_high": [],
        }
        valid_pair_count = 0

        for date in sorted(factors_by_date):
            current_assets = {
                asset for (price_date, asset), _close in prices.items() if price_date == date
            }
            factor_rows = factors_by_date[date]
            portfolio_rows = [
                row
                for row in factor_rows
                if (date, row["asset_id"]) in prices
            ]
            factor_count = len(portfolio_rows)
            if current_assets:
                coverage.append(
                    {
                        "date": date,
                        "asset_count": len(current_assets),
                        "factor_count": factor_count,
                        "coverage": factor_count / len(current_assets),
                    }
                )

            if len(portfolio_rows) >= group_count:
                portfolio_groups = _assign_groups(portfolio_rows, group_count)
                low_group = 1
                high_group = group_count
                portfolios_by_direction["high_minus_low"].append(
                    (
                        date,
                        _portfolio_weights(
                            portfolio_groups[high_group], portfolio_groups[low_group]
                        ),
                    )
                )
                portfolios_by_direction["low_minus_high"].append(
                    (
                        date,
                        _portfolio_weights(
                            portfolio_groups[low_group], portfolio_groups[high_group]
                        ),
                    )
                )

            for horizon in forward_return_horizons:
                target_date = _target_date(calendar, date, horizon)
                if target_date is None:
                    warnings.append(
                        f"Skipped {date} horizon {horizon}: target date outside backtest calendar."
                    )
                    continue

                cross_section = []
                for row in portfolio_rows:
                    asset_id = row["asset_id"]
                    current_close = prices[(date, asset_id)]
                    target_close = prices.get((target_date, asset_id))
                    if target_close is None:
                        continue
                    forward_return = target_close / current_close - 1.0
                    if not math.isfinite(forward_return):
                        raise ValueError("non-finite forward return")
                    cross_section.append(
                        {
                            "asset_id": asset_id,
                            "factor_value": row["factor_value"],
                            "forward_return": forward_return,
                        }
                    )
                if not cross_section:
                    continue
                valid_pair_count += len(cross_section)

                if len(cross_section) >= 2:
                    factor_vector = [row["factor_value"] for row in cross_section]
                    return_vector = [row["forward_return"] for row in cross_section]
                    pearson = _pearson(factor_vector, return_vector)
                    spearman = _spearman(factor_vector, return_vector)
                    if pearson is not None:
                        ic_series.append(
                            {
                                "date": date,
                                "horizon": horizon,
                                "value": pearson,
                                "sample_size": len(cross_section),
                            }
                        )
                    if spearman is not None:
                        rank_ic_series.append(
                            {
                                "date": date,
                                "horizon": horizon,
                                "value": spearman,
                                "sample_size": len(cross_section),
                            }
                        )

                if len(cross_section) < group_count:
                    warnings.append(
                        f"Skipped group returns for {date} horizon {horizon}: sample size below group_count."
                    )
                    continue

                groups = _assign_groups(cross_section, group_count)
                group_mean_returns = {
                    group: round(mean(row["forward_return"] for row in members), 12)
                    for group, members in groups.items()
                }
                for group, members in sorted(groups.items()):
                    group_returns.append(
                        {
                            "date": date,
                            "horizon": horizon,
                            "group": group,
                            "return": group_mean_returns[group],
                            "asset_count": len(members),
                        }
                    )
                low_group = 1
                high_group = group_count
                high_minus_low = round(
                    group_mean_returns[high_group] - group_mean_returns[low_group], 12
                )
                low_minus_high = -high_minus_low
                long_short_returns.extend(
                    [
                        {
                            "date": date,
                            "horizon": horizon,
                            "return": high_minus_low,
                            "long_group": high_group,
                            "short_group": low_group,
                        },
                        {
                            "date": date,
                            "horizon": horizon,
                            "return": low_minus_high,
                            "long_group": low_group,
                            "short_group": high_group,
                        },
                    ]
                )

        if valid_pair_count == 0:
            raise ValueError("no valid forward return pairs")
        if not ic_series or not rank_ic_series:
            raise ValueError("no valid IC or Rank IC samples")
        if not group_returns:
            raise ValueError("no valid group return samples")

        for direction, dated_weights in portfolios_by_direction.items():
            turnover.extend(_turnover_rows(direction, dated_weights))

        summary_metrics = _summary_metrics(
            forward_return_horizons,
            ic_series,
            rank_ic_series,
            long_short_returns,
            turnover,
            coverage,
        )
        return BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": research_id,
                "factor_name": factor_name,
                "forward_return_horizons": forward_return_horizons,
                "ic_series": ic_series,
                "rank_ic_series": rank_ic_series,
                "summary_metrics": summary_metrics,
                "group_returns": group_returns,
                "long_short_returns": long_short_returns,
                "turnover": turnover,
                "coverage": coverage,
                "assumptions": {
                    "price_rule": "close_to_forward_close",
                    "adjustment": "raw_unadjusted_close",
                    "cost_application": "gross_returns_only",
                    "costs": costs,
                },
                "warnings": warnings,
            }
        )


def _selected_factor_rows(
    factor_values: FactorValueSchema, factor_name: str
) -> dict[str, list[dict[str, Any]]]:
    factors_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_date_assets: set[tuple[str, str]] = set()

    for row in factor_values.to_dict()["rows"]:
        if row["factor_name"] != factor_name:
            continue

        date = row["date"]
        asset_id = row["asset_id"]
        date_asset = (date, asset_id)
        if date_asset in seen_date_assets:
            raise ValueError("duplicate factor rows")

        factor_value = row["factor_value"]
        if (
            isinstance(factor_value, bool)
            or not isinstance(factor_value, int | float)
            or not math.isfinite(float(factor_value))
        ):
            raise ValueError("non-finite factor value")

        seen_date_assets.add(date_asset)
        factors_by_date[date].append(
            {
                **row,
                "factor_value": float(factor_value),
            }
        )

    return factors_by_date


def _target_date(calendar: list[str], date: str, horizon: int) -> str | None:
    try:
        index = calendar.index(date)
    except ValueError:
        return None
    target_index = index + horizon
    return calendar[target_index] if target_index < len(calendar) else None


def _pearson(left: list[float], right: list[float]) -> float | None:
    left_mean = mean(left)
    right_mean = mean(right)
    numerator = sum(
        (x - left_mean) * (y - right_mean)
        for x, y in zip(left, right, strict=True)
    )
    left_ss = sum((x - left_mean) ** 2 for x in left)
    right_ss = sum((y - right_mean) ** 2 for y in right)
    denominator = math.sqrt(left_ss * right_ss)
    if denominator == 0:
        return None
    return numerator / denominator


def _average_ranks(values: list[float]) -> list[float]:
    sorted_pairs = sorted(enumerate(values), key=lambda item: item[1])
    ranks = [0.0] * len(values)
    index = 0
    while index < len(sorted_pairs):
        end = index
        while (
            end + 1 < len(sorted_pairs)
            and sorted_pairs[end + 1][1] == sorted_pairs[index][1]
        ):
            end += 1
        average_rank = (index + 1 + end + 1) / 2
        for offset in range(index, end + 1):
            ranks[sorted_pairs[offset][0]] = average_rank
        index = end + 1
    return ranks


def _spearman(left: list[float], right: list[float]) -> float | None:
    return _pearson(_average_ranks(left), _average_ranks(right))


def _assign_groups(
    rows: list[dict[str, Any]], group_count: int
) -> dict[int, list[dict[str, Any]]]:
    ordered = sorted(rows, key=lambda row: (row["factor_value"], row["asset_id"]))
    groups: dict[int, list[dict[str, Any]]] = {
        group: [] for group in range(1, group_count + 1)
    }
    for index, row in enumerate(ordered):
        group = min(group_count, int(index * group_count / len(ordered)) + 1)
        groups[group].append(row)
    return groups


def _portfolio_weights(
    long_rows: list[dict[str, Any]], short_rows: list[dict[str, Any]]
) -> dict[str, float]:
    weights: dict[str, float] = {}
    for row in long_rows:
        weights[row["asset_id"]] = weights.get(row["asset_id"], 0.0) + 1.0 / len(
            long_rows
        )
    for row in short_rows:
        weights[row["asset_id"]] = weights.get(row["asset_id"], 0.0) - 1.0 / len(
            short_rows
        )
    return weights


def _turnover_rows(
    portfolio: str, dated_weights: list[tuple[str, dict[str, float]]]
) -> list[dict[str, Any]]:
    rows = []
    previous: dict[str, float] | None = None
    for date, weights in dated_weights:
        if previous is not None:
            assets = set(previous) | set(weights)
            value = 0.5 * sum(
                abs(weights.get(asset, 0.0) - previous.get(asset, 0.0))
                for asset in assets
            )
            rows.append({"date": date, "portfolio": portfolio, "value": value})
        previous = weights
    return rows


def _summary_metrics(
    horizons: list[int],
    ic_series: list[dict[str, Any]],
    rank_ic_series: list[dict[str, Any]],
    long_short_returns: list[dict[str, Any]],
    turnover: list[dict[str, Any]],
    coverage: list[dict[str, Any]],
) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for horizon in horizons:
        ic_values = [row["value"] for row in ic_series if row["horizon"] == horizon]
        rank_values = [
            row["value"] for row in rank_ic_series if row["horizon"] == horizon
        ]
        high_minus_low = [
            row["return"]
            for row in long_short_returns
            if row["horizon"] == horizon and row["long_group"] > row["short_group"]
        ]
        low_minus_high = [
            row["return"]
            for row in long_short_returns
            if row["horizon"] == horizon and row["long_group"] < row["short_group"]
        ]
        metrics[f"h{horizon}.ic_mean"] = mean(ic_values) if ic_values else 0.0
        metrics[f"h{horizon}.ic_std"] = pstdev(ic_values) if len(ic_values) > 1 else 0.0
        metrics[f"h{horizon}.icir"] = (
            metrics[f"h{horizon}.ic_mean"] / metrics[f"h{horizon}.ic_std"]
            if metrics[f"h{horizon}.ic_std"]
            else 0.0
        )
        metrics[f"h{horizon}.rank_ic_mean"] = (
            mean(rank_values) if rank_values else 0.0
        )
        metrics[f"h{horizon}.rank_ic_std"] = (
            pstdev(rank_values) if len(rank_values) > 1 else 0.0
        )
        metrics[f"h{horizon}.rank_icir"] = (
            metrics[f"h{horizon}.rank_ic_mean"]
            / metrics[f"h{horizon}.rank_ic_std"]
            if metrics[f"h{horizon}.rank_ic_std"]
            else 0.0
        )
        metrics[f"h{horizon}.high_minus_low_mean"] = (
            mean(high_minus_low) if high_minus_low else 0.0
        )
        metrics[f"h{horizon}.low_minus_high_mean"] = (
            mean(low_minus_high) if low_minus_high else 0.0
        )
    for portfolio in ("high_minus_low", "low_minus_high"):
        values = [row["value"] for row in turnover if row["portfolio"] == portfolio]
        metrics[f"{portfolio}.turnover_mean"] = mean(values) if values else 0.0
    metrics["coverage_mean"] = (
        mean(row["coverage"] for row in coverage) if coverage else 0.0
    )
    return metrics
