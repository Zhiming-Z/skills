---
name: daily-risk-audit-report
description: Generate a concise Chinese daily micro-batch risk/audit status report from backlog-stats, micro-batch-risk-stats, and micro-batch-manual-review-stats HTTP APIs. Use when the user asks for yesterday's data status, daily audit report, how many calls/orders ran, A/B/C/D risk counts, category breakdowns, stage-2 review volume and changes, manual review volume, accuracy, or a clear one-page operational risk summary.
---

# Daily Risk Audit Report

Create a one-page Chinese daily risk/audit report for one business date, usually yesterday.

## Core Workflow

1. Decide `biz_date`.
   - Default to yesterday in `Asia/Shanghai`.
   - If the user says "昨天", use yesterday's date.
   - If the user provides `YYYYMMDD` or `YYYY-MM-DD`, use that exact date.
2. Run the bundled script:

```bash
python3 <skill_dir>/scripts/generate_daily_audit_report.py --date YYYYMMDD
```

3. Read `summary.md` first and answer with the high-signal parts:
   - Overall volume and processing status.
   - A/B/C/D and AB final risk counts.
   - Top category counts.
   - Stage-2 reviewed count and changed count.
   - Manual reviewed count, correct count, incorrect count, accuracy.
   - Any data-quality warning, especially `classification_missing_count > 0` or failed ingest count.

## Data Sources

Base URL:

```text
http://154.198.163.152:38008
```

Endpoints used serially:

```text
/api/v1/ingest/backlog-stats?created_from=YYYY-MM-DD%2000:00:00&created_to=YYYY-MM-DD%2000:00:00
/api/v1/pipeline/reports/micro-batch-risk-stats?biz_date=YYYYMMDD
/api/v1/pipeline/reports/micro-batch-manual-review-stats?biz_date=YYYYMMDD
```

The risk-stats endpoint is expected to use `daily_report_items.biz_date` as the main total-count口径 and may include:

```text
classification_found_count
classification_missing_count
stage2_reviewed_count
stage2_changed_count
stage2_unchanged_count
stage2_changed_category_count
stage2_changed_risk_level_count
final_distribution
final_category_distribution
final_risk_category_cross
risk_level_by_p_distribution
```

## Script

Use:

```bash
python3 <skill_dir>/scripts/generate_daily_audit_report.py
python3 <skill_dir>/scripts/generate_daily_audit_report.py --date 20260610
python3 <skill_dir>/scripts/generate_daily_audit_report.py --date 20260610 --output-dir /tmp/daily-risk-audit
python3 <skill_dir>/scripts/generate_daily_audit_report.py --base-url http://host:port
```

Outputs:

```text
summary.md
report.json
```

## Report Shape

Prefer this answer structure:

```text
昨天 YYYY-MM-DD 的整体数据：
- 跑量：12,155 单，完成 8,830，过滤 3,317，失败 8。
- 最终风险：A 196，B 605，AB 801；C 6,145，D 5,209。
- Top 分类：normal 6,145，other 5,203，data_leak 434，violent 281...
- 二阶段复核：复核 434 条，改判 N 条，其中类别变化 X 条、等级变化 Y 条。
- 人工审核：审核 103 条，正确 101，错误 2，准确率 98.1%。
- 异常提醒：classification_missing_count=37，说明日报有行但 classification_results 缺失。
```

Then include compact tables only if useful. Keep the first paragraph actionable and scan-friendly.

## Interpretation Rules

- Treat `backlog-stats.total`, `manual-review-stats.overall.total_count`, and `risk-stats.total_count` as the main daily volume. If they differ, call it out.
- Use `final_distribution` for final risk level counts.
- Use `final_category_distribution` for final category counts.
- Use `stage2_reviewed_count` and `stage2_changed_count` for second-stage review effectiveness.
- Use `manual-review-stats.overall` for manual review accuracy.
- Use `items` in manual-review-stats to identify weak categories such as `misconduct/A`.
- Do not treat `stage2_reviewed_count` as changed count.
- Do not treat `review_changed` as manual review.
