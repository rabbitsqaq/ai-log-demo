import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path


def build_prompt(report: dict) -> str:
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    return (
        "你是嵌入式与物联网运维助手。请根据以下传感器/串口日志分析 JSON 报告，"
        "输出简洁的中文巡检摘要，包含：\n"
        "1. 整体状态与日志概况\n"
        "2. 关键告警归类（通信/CRC/Wi-Fi 与环境阈值超限）\n"
        "3. 最优先的排查建议（按硬件/链路/采样顺序）\n"
        "不要编造报告里没有的数据。\n\n"
        f"{payload}"
    )


def call_llm(
    api_key: str,
    base_url: str,
    model: str,
    prompt: str,
    timeout: int = 30,
) -> str:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "你严谨、务实，只基于输入 JSON 做结论。"},
            {"role": "user", "content": prompt},
        ],
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"API HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error calling {endpoint}: {e.reason}") from e

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"Unexpected API response: {data}")
    return choices[0]["message"]["content"].strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize log report JSON using an LLM API.")
    parser.add_argument("--offline", action="store_true", help="Generate local summary without API key")
    parser.add_argument("report_file", type=Path, help="Path to report.json")
    parser.add_argument("--out", type=Path, default=Path("summary.md"), help="Output Markdown path")
    parser.add_argument(
        "--base-url",
        default=os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1"),
        help="OpenAI-compatible API base URL",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("LLM_MODEL", "deepseek-chat"),
        help="Model name",
    )
    parser.add_argument(
        "--api-key-env",
        default="LLM_API_KEY",
        help="Environment variable holding the API key",
    )
    args = parser.parse_args()

    if not args.report_file.exists():
        raise FileNotFoundError(f"Report not found: {args.report_file}")

    api_key = os.getenv(args.api_key_env) or os.getenv("DEEPSEEK_API_KEY")
    report = json.loads(args.report_file.read_text(encoding="utf-8"))

    if args.offline:
        levels = ", ".join(f"{k}:{v}" for k, v in report.get("level_counts", {}).items()) or "无"
        reasons = ", ".join({a["reason"] for a in report.get("alerts", [])}) or "无"
        summary = (
            f"1. 概况：共 {report.get('total_lines', 0)} 行，未解析 {report.get('unparsed_lines', 0)} 行，级别分布 {levels}。\n"
            f"2. 告警：共 {report.get('alert_count', 0)} 条，触发原因包括 {reasons}。\n"
            "3. 建议：先核查串口 CRC/Wi-Fi 重试，再复核 PM2.5 与 CO2 采样与阈值。"
        )
        model_label = "offline-rule"
    else:
        if not api_key:
            raise RuntimeError(
                f"Missing API key. Set {args.api_key_env} (or DEEPSEEK_API_KEY) in environment, "
                "or pass --offline."
            )
        summary = call_llm(
            api_key=api_key,
            base_url=args.base_url,
            model=args.model,
            prompt=build_prompt(report),
        )
        model_label = args.model

    markdown = (
        f"# 日志巡检摘要\n\n"
        f"- 来源报告：`{args.report_file}`\n"
        f"- 模型：`{model_label}`\n\n"
        f"{summary}\n"
    )
    args.out.write_text(markdown, encoding="utf-8")
    print(f"Summary saved to: {args.out}")


if __name__ == "__main__":
    main()