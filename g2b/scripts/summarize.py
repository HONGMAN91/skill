"""Recalculate the G2B summary from normalized, key-free evidence."""

import argparse
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
from pathlib import Path
from statistics import mean


BASELINE = Decimal(100)
DISPLAY_STEP = Decimal("0.0001")
PERCENTILES = (Decimal("0.25"), Decimal("0.50"), Decimal("0.75"))


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Expected an ISO 8601 timestamp with a time zone")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid ISO 8601 timestamp") from None
    if parsed.utcoffset() is None:
        raise ValueError("Timestamp must include a time zone")
    return parsed


def percentile(ordered, fraction):
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def display(value):
    rounded = value.quantize(DISPLAY_STEP, rounding=ROUND_HALF_UP)
    return str(abs(rounded) if not rounded else rounded)


def eligibility_conditions(record, expected_notice):
    if not isinstance(record, dict) or record.get("source_kind") != "official_notice":
        raise ValueError("Official notice eligibility evidence is required")
    notice = record.get("notice")
    if (
        not isinstance(notice, list) or len(notice) != 2
        or not all(isinstance(part, str) and part.strip() for part in notice)
        or tuple(notice[:len(expected_notice)]) != expected_notice
    ):
        raise ValueError("Eligibility evidence must identify the applicable notice and revision")
    for field in ("source", "section", "excerpt", "location_basis"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            raise ValueError("Eligibility evidence lacks a source, clause, excerpt or location basis")
    conditions = []
    for field in ("regions", "qualifiers"):
        values = record.get(field)
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            raise ValueError("Eligibility regions and qualifiers must be string arrays")
        conditions.append(frozenset(value.strip() for value in values))
    regions, qualifiers = conditions
    location_basis = record["location_basis"].strip()
    if (not regions) != (location_basis == "unrestricted"):
        raise ValueError("Regions and location basis contradict each other")
    return regions, location_basis, qualifiers


def included_observations(evidence, require_notice_evidence):
    as_of = timestamp(evidence["as_of"])
    target = evidence.get("target_bid_no")
    target_eligibility = None
    if require_notice_evidence and evidence.get("target_eligibility") is not None:
        if not isinstance(target, str) or not target.strip():
            raise ValueError("Target notice identity is required for eligibility verification")
        order = evidence.get("target_bid_ord")
        if not isinstance(order, str) or not order.strip():
            raise ValueError("Target notice revision is required for eligibility verification")
        target_eligibility = eligibility_conditions(evidence["target_eligibility"], (target, order))
    seen = set()
    selected_projects = set()
    observations = []
    for row in evidence["candidates"]:
        key = row["key"]
        if not isinstance(key, list) or len(key) != 4 or not all(
            isinstance(part, str) and part for part in key
        ):
            raise ValueError("A candidate needs four nonempty string identifiers")
        key = tuple(key)
        if key in seen:
            raise ValueError("Duplicate candidate key")
        seen.add(key)
        if type(row["included"]) is not bool:
            raise ValueError("included must be a boolean")
        if not row["included"]:
            continue
        if require_notice_evidence:
            conditions = eligibility_conditions(row.get("eligibility"), key[:2])
            if target_eligibility is None or conditions != target_eligibility:
                raise ValueError("Included candidate eligibility does not match the verified target notice")
        project = (key[0], key[2])
        if project in selected_projects:
            raise ValueError("More than one included round for a notice and classification")
        selected_projects.add(project)
        available = timestamp(row["available_at"])
        if key[0] == target or available >= as_of:
            raise ValueError("Target notice or data unavailable at the analysis cutoff is included")
        basis, planned = row["basis"], row["planned"]
        if not all(type(amount) is int and amount > 0 for amount in (basis, planned)):
            raise ValueError("Included basis and planned prices must be positive integers")
        close = timestamp(row["bid_close_at"]) if row.get("bid_close_at") is not None else None
        if close is not None and close >= available:
            raise ValueError("Bid closing time must precede opening-result availability")
        observations.append((key[0], available, close, BASELINE * planned / basis))
    return observations


def backtest(observations):
    model_errors, baseline_errors = [], []
    covered = 0
    for notice, _, close, actual in observations:
        if close is None:
            continue
        training = sorted(value for other, available, _, value in observations
                          if other != notice and available < close)
        if len(training) < 10:
            continue
        p25, p50, p75 = (percentile(training, p) for p in PERCENTILES)
        model_errors.append(abs(actual - p50))
        baseline_errors.append(abs(actual - BASELINE))
        covered += p25 <= actual <= p75

    count = len(model_errors)
    result = {"n": count, "limited": count < 10}
    if count:
        model_mae, baseline_mae = mean(model_errors), mean(baseline_errors)
        gain = baseline_mae - model_mae
        result.update(model_mae_pp=display(model_mae), baseline_mae_pp=display(baseline_mae),
                      gain_pp=display(gain), coverage_pct=display(BASELINE * covered / count),
                      gain_below_reporting_threshold=gain < Decimal("0.05"))
    return result


def summarize(evidence):
    with localcontext() as context:
        context.prec = 40
        if type(evidence.get("partial")) is not bool:
            raise ValueError("partial must be a boolean")
        version = evidence.get("schema_version", 1)
        if type(version) is not int or version not in (1, 2):
            raise ValueError("Unsupported evidence schema version")
        observations = included_observations(evidence, require_notice_evidence=version == 2)
        ordered = sorted(row[3] for row in observations)
        count = len(ordered)
        status = "산출" if count >= 20 else "소표본 참고" if count >= 10 else "보류"
        if version == 2 and evidence["partial"] and count >= 10:
            status = "부분 수집 참고"
        result = dict(as_of=evidence["as_of"], status=status, n=count,
                      partial=evidence["partial"], backtest=backtest(observations))
        if count >= 10:
            p25, p50, p75 = (percentile(ordered, p) for p in PERCENTILES)
            result.update(p25_pct=display(p25), p50_pct=display(p50), p75_pct=display(p75),
                          delta_pp=display(p50 - BASELINE))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--output", type=Path, help="Write a new UTF-8 summary file")
    args = parser.parse_args()
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8-sig"))
        summary = summarize(evidence)
        result = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
        if args.output is not None:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(result)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        safe_message = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"Evidence invalid: {safe_message}\n")
    if args.output is None:
        print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
