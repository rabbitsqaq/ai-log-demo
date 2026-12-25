import argparse
import json
import re
from pathlib import Path

LINE_PATTERN = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+\[(?P<level>[A-Z]+)\]\s+(?P<body>.+)$"
)
KV_PATTERN = re.compile(r"(\w+)=([^\s]+)")


def parse_line(line: str) -> dict | None:
    match = LINE_PATTERN.match(line.strip())
    if not match:
        return None
    record = match.groupdict()
    record["fields"] = dict(KV_PATTERN.findall(record["body"]))
    return record


def analyze_log(log_path: Path, pm25_threshold: float, co2_threshold: float) -> dict:
    total_lines = 0
    unparsed_lines = 0
    level_counts: dict[str, int] = {}
    alerts: list[dict] = []

    with log_path.open("r", encoding="utf-8") as f:
        for line_no, raw_line in enumerate(f, start=1):
            if not raw_line.strip():
                continue
            total_lines += 1
            parsed = parse_line(raw_line)
            if not parsed:
                unparsed_lines += 1
                continue

            level = parsed["level"]
            level_counts[level] = level_counts.get(level, 0) + 1
            fields = parsed["fields"]

            if level in {"WARN", "ERROR"}:
                alerts.append(
                    {
                        "line": line_no,
                        "ts": parsed["ts"],
                        "reason": f"level={level}",
                        "raw": raw_line.strip(),
                    }
                )

            try:
                pm25 = float(fields["pm25"]) if "pm25" in fields else None
                co2 = float(fields["co2"]) if "co2" in fields else None
            except ValueError:
                pm25 = None
                co2 = None

            if pm25 is not None and pm25 > pm25_threshold:
                alerts.append(
                    {
                        "line": line_no,
                        "ts": parsed["ts"],
                        "reason": f"pm25>{pm25_threshold} ({pm25})",
                        "raw": raw_line.strip(),
                    }
                )

            if co2 is not None and co2 > co2_threshold:
                alerts.append(
                    {
                        "line": line_no,
                        "ts": parsed["ts"],
                        "reason": f"co2>{co2_threshold} ({co2})",
                        "raw": raw_line.strip(),
                    }
                )

    return {
        "file": str(log_path),
        "total_lines": total_lines,
        "unparsed_lines": unparsed_lines,
        "level_counts": level_counts,
        "alert_count": len(alerts),
        "alerts": alerts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze sensor/UART logs into JSON.")
    parser.add_argument("log_file", type=Path, help="Path to log file")
    parser.add_argument("--pm25-max", type=float, default=75.0, help="PM2.5 alert threshold")
    parser.add_argument("--co2-max", type=float, default=1000.0, help="CO2 alert threshold")
    parser.add_argument("--out", type=Path, default=Path("report.json"), help="Output JSON path")
    args = parser.parse_args()

    if not args.log_file.exists():
        raise FileNotFoundError(f"Log file not found: {args.log_file}")

    report = analyze_log(args.log_file, args.pm25_max, args.co2_max)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Alerts: {report['alert_count']} | Report saved to: {args.out}")


if __name__ == "__main__":
    main()