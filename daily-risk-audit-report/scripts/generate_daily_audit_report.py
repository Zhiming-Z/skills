#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


DEFAULT_BASE_URL = "http://154.198.163.152:38008"
TZ = ZoneInfo("Asia/Shanghai")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a daily micro-batch risk audit report.")
    parser.add_argument("--date", default="", help="Business date, YYYYMMDD or YYYY-MM-DD. Default: yesterday in Asia/Shanghai.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="API base URL.")
    parser.add_argument("--output-dir", default="", help="Output directory. Default: ./daily-risk-audit-YYYYMMDD")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP timeout seconds.")
    return parser.parse_args()


def normalize_date(value: str) -> str:
    if not value:
        return (datetime.now(TZ).date() - timedelta(days=1)).strftime("%Y%m%d")
    text = value.strip().replace("-", "")
    if len(text) != 8 or not text.isdigit():
        raise ValueError("--date must be YYYYMMDD or YYYY-MM-DD")
    datetime.strptime(text, "%Y%m%d")
    return text


def day_bounds(biz_date: str) -> tuple[str, str]:
    start = datetime.strptime(biz_date, "%Y%m%d")
    end = start + timedelta(days=1)
    return start.strftime("%Y-%m-%d 00:00:00"), end.strftime("%Y-%m-%d 00:00:00")


def get_json(url: str, timeout: float) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if payload.get("code") != 200:
        raise RuntimeError(f"API returned code={payload.get('code')}: {payload.get('message')}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("API response data is not an object")
    return data


def fetch_all(base_url: str, biz_date: str, timeout: float) -> dict[str, Any]:
    base = base_url.rstrip("/")
    created_from, created_to = day_bounds(biz_date)
    backlog_query = urllib.parse.urlencode({"created_from": created_from, "created_to": created_to})
    urls = {
        "backlog": f"{base}/api/v1/ingest/backlog-stats?{backlog_query}",
        "risk": f"{base}/api/v1/pipeline/reports/micro-batch-risk-stats?biz_date={biz_date}",
        "manual": f"{base}/api/v1/pipeline/reports/micro-batch-manual-review-stats?biz_date={biz_date}",
    }
    result: dict[str, Any] = {"biz_date": biz_date, "urls": urls, "errors": {}}
    for name, url in urls.items():
        try:
            result[name] = get_json(url, timeout)
        except Exception as exc:  # noqa: BLE001
            result["errors"][name] = str(exc)
            result[name] = {}
    return result


def num(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def fmt_int(value: Any) -> str:
    return f"{num(value):,}"


def fmt_pct(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "-"


def risk_line(dist: dict[str, Any]) -> str:
    return (
        f"A {fmt_int(dist.get('A'))}，B {fmt_int(dist.get('B'))}，"
        f"AB {fmt_int(dist.get('AB'))}；C {fmt_int(dist.get('C'))}，D {fmt_int(dist.get('D'))}"
    )


def top_items(mapping: dict[str, Any], limit: int = 8) -> list[tuple[str, int]]:
    return sorted(((str(k), num(v)) for k, v in mapping.items()), key=lambda item: item[1], reverse=True)[:limit]


def table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def build_markdown(report: dict[str, Any]) -> str:
    biz_date = report["biz_date"]
    display_date = datetime.strptime(biz_date, "%Y%m%d").strftime("%Y-%m-%d")
    backlog = report.get("backlog") or {}
    risk = report.get("risk") or {}
    manual = report.get("manual") or {}
    errors = report.get("errors") or {}

    status_counts = backlog.get("status_counts") or {}
    backlog_counts = backlog.get("backlog_counts") or {}
    final_dist = risk.get("final_distribution") or risk.get("risk_level_distribution") or {}
    stage1_dist = risk.get("stage1_distribution") or {}
    final_categories = risk.get("final_category_distribution") or risk.get("category_distribution") or {}
    manual_overall = manual.get("overall") or {}

    lines: list[str] = []
    lines.append(f"# 每日稽核日报 - {display_date}")
    lines.append("")

    if errors:
        lines.append("## 数据拉取异常")
        for name, error in errors.items():
            lines.append(f"- {name}: {error}")
        lines.append("")

    total = risk.get("total_count") or manual_overall.get("total_count") or backlog.get("total")
    completed = status_counts.get("completed")
    filtered = status_counts.get("filtered")
    failed = status_counts.get("failed")
    stage2_reviewed = risk.get("stage2_reviewed_count")
    stage2_changed = risk.get("stage2_changed_count")
    manual_reviewed = manual_overall.get("reviewed_count")
    manual_correct = manual_overall.get("correct_count")
    manual_incorrect = manual_overall.get("incorrect_count")

    lines.append("## 一句话结论")
    lines.append(
        f"{display_date} 共处理 {fmt_int(total)} 单；最终风险 {risk_line(final_dist)}。"
        f"二阶段复核 {fmt_int(stage2_reviewed)} 条，改判 {fmt_int(stage2_changed)} 条；"
        f"人工审核 {fmt_int(manual_reviewed)} 条，正确 {fmt_int(manual_correct)} 条，"
        f"错误 {fmt_int(manual_incorrect)} 条，准确率 {fmt_pct(manual_overall.get('correct_rate_percent'))}。"
    )
    lines.append("")

    lines.append("## 核心指标")
    lines.append(table(
        ["指标", "数值"],
        [
            ["入口总量", fmt_int(backlog.get("total") or total)],
            ["完成 / 过滤 / 失败", f"{fmt_int(completed)} / {fmt_int(filtered)} / {fmt_int(failed)}"],
            ["最终 A / B / AB", f"{fmt_int(final_dist.get('A'))} / {fmt_int(final_dist.get('B'))} / {fmt_int(final_dist.get('AB'))}"],
            ["最终 C / D", f"{fmt_int(final_dist.get('C'))} / {fmt_int(final_dist.get('D'))}"],
            ["二阶段复核 / 改判", f"{fmt_int(stage2_reviewed)} / {fmt_int(stage2_changed)}"],
            ["人工审核正确率", f"{manual_overall.get('display', '0 / 0')} ({fmt_pct(manual_overall.get('correct_rate_percent'))})"],
            ["classification found / missing", f"{fmt_int(risk.get('classification_found_count'))} / {fmt_int(risk.get('classification_missing_count'))}"],
        ],
    ))
    lines.append("")

    lines.append("## 风险等级分布")
    lines.append(table(
        ["口径", "A", "B", "AB", "C", "D", "Total"],
        [
            ["Stage1", fmt_int(stage1_dist.get("A")), fmt_int(stage1_dist.get("B")), fmt_int(stage1_dist.get("AB")), fmt_int(stage1_dist.get("C")), fmt_int(stage1_dist.get("D")), fmt_int(stage1_dist.get("total"))],
            ["Final", fmt_int(final_dist.get("A")), fmt_int(final_dist.get("B")), fmt_int(final_dist.get("AB")), fmt_int(final_dist.get("C")), fmt_int(final_dist.get("D")), fmt_int(final_dist.get("total"))],
        ],
    ))
    lines.append("")

    lines.append("## 最终分类 Top")
    lines.append(table(
        ["分类", "数量"],
        [[name, fmt_int(count)] for name, count in top_items(final_categories, limit=10)],
    ))
    lines.append("")

    lines.append("## 二阶段复核")
    lines.append(table(
        ["指标", "数量"],
        [
            ["复核成功", fmt_int(risk.get("stage2_reviewed_count"))],
            ["保持不变", fmt_int(risk.get("stage2_unchanged_count"))],
            ["发生改判", fmt_int(risk.get("stage2_changed_count"))],
            ["类别变化", fmt_int(risk.get("stage2_changed_category_count"))],
            ["等级变化", fmt_int(risk.get("stage2_changed_risk_level_count"))],
        ],
    ))
    lines.append("")

    lines.append("## 人工审核")
    lines.append(table(
        ["指标", "数量/比例"],
        [
            ["待审核", fmt_int(manual_overall.get("pending_count"))],
            ["已审核", fmt_int(manual_overall.get("reviewed_count"))],
            ["正确", fmt_int(manual_overall.get("correct_count"))],
            ["错误", fmt_int(manual_overall.get("incorrect_count"))],
            ["准确率", fmt_pct(manual_overall.get("correct_rate_percent"))],
        ],
    ))
    manual_items = manual.get("items") or []
    reviewed_items = [item for item in manual_items if num(item.get("reviewed_count")) > 0]
    if reviewed_items:
        lines.append("")
        lines.append("### 已审核分类准确率")
        lines.append(table(
            ["分类/等级", "正确/审核", "准确率", "错误"],
            [
                [
                    item.get("label", f"{item.get('category')}/{item.get('risk_level')}"),
                    item.get("display", "0 / 0"),
                    fmt_pct(item.get("correct_rate_percent")),
                    fmt_int(item.get("incorrect_count")),
                ]
                for item in reviewed_items
            ],
        ))
    lines.append("")

    warnings: list[str] = []
    if num(risk.get("classification_missing_count")):
        warnings.append(f"classification_missing_count={fmt_int(risk.get('classification_missing_count'))}，日报有行但 classification_results 缺失。")
    if num(failed):
        warnings.append(f"ingest failed={fmt_int(failed)}，需要关注失败原因。")
    retryable = (backlog_counts or {}).get("retryable_terminal")
    if num(retryable):
        warnings.append(f"retryable_terminal={fmt_int(retryable)}，包含 filtered/failed 等终态重试候选。")
    if warnings:
        lines.append("## 异常提醒")
        for warning in warnings:
            lines.append(f"- {warning}")
        lines.append("")

    lines.append("## 接口来源")
    for name, url in (report.get("urls") or {}).items():
        lines.append(f"- {name}: `{url}`")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    try:
        biz_date = normalize_date(args.date)
        output_dir = Path(args.output_dir) if args.output_dir else Path(f"daily-risk-audit-{biz_date}")
        output_dir.mkdir(parents=True, exist_ok=True)
        report = fetch_all(args.base_url, biz_date, args.timeout)
        markdown = build_markdown(report)
        (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (output_dir / "summary.md").write_text(markdown, encoding="utf-8")
        print(output_dir / "summary.md")
        return 0 if not report.get("errors") else 2
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
