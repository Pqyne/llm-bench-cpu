#!/usr/bin/env python3
"""
llm-bench-cpu
CLI benchmark tool for local LLM inference on CPU.
Measures latency, TTFT, and tokens/sec and outputs Markdown or JSON reports.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Optional


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


@dataclass
class SystemInfo:
    os_name: str
    cpu_arch: str
    cpu_cores: int
    ram_gb: Optional[float]


@dataclass
class BenchResult:
    model: str
    run: int
    ttft_sec: float
    total_sec: float
    approx_tokens: int
    tokens_per_sec: float


def _get_ram_gb() -> Optional[float]:
    if platform.system() == "Windows":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024 ** 3), 2)
        except Exception:
            return None
    try:
        if os.path.exists("/proc/meminfo"):
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        kb = int(line.split()[1])
                        return round(kb / (1024 ** 2), 2)
    except Exception:
        return None
    return None


def get_system_info() -> SystemInfo:
    return SystemInfo(
        os_name=f"{platform.system()} {platform.release()}",
        cpu_arch=platform.machine() or "unknown",
        cpu_cores=os.cpu_count() or 1,
        ram_gb=_get_ram_gb(),
    )


def estimate_tokens(text: str) -> int:
    # Simple word/char heuristic when server doesn't return token count
    if not text.strip():
        return 0
    by_words = int(len(text.split()) * 1.3)
    by_chars = max(1, len(text) // 4)
    return max(by_words, by_chars)


def run_single_mock(model: str, run_idx: int, max_tokens: int) -> BenchResult:
    time.sleep(0.05)
    approx_tokens = min(max_tokens, 64)
    ttft_sec = 0.18 + (run_idx * 0.01)
    total_sec = ttft_sec + (approx_tokens / 18.5)
    return BenchResult(
        model=model,
        run=run_idx,
        ttft_sec=round(ttft_sec, 3),
        total_sec=round(total_sec, 3),
        approx_tokens=approx_tokens,
        tokens_per_sec=round(approx_tokens / total_sec, 2),
    )


def run_single_http(
    endpoint: str,
    model: str,
    prompt: str,
    max_tokens: int,
    run_idx: int,
    timeout: int,
) -> BenchResult:
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "stream": True,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()
    ttft: Optional[float] = None
    chunks: list[str] = []

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                event = json.loads(data_str)
            except json.JSONDecodeError:
                continue
            delta = (
                event.get("choices", [{}])[0]
                .get("delta", {})
                .get("content", "")
            )
            if delta:
                if ttft is None:
                    ttft = time.perf_counter() - start
                chunks.append(delta)

    total_sec = max(time.perf_counter() - start, 1e-6)
    if ttft is None:
        ttft = total_sec
    approx_tokens = estimate_tokens("".join(chunks))
    tps = approx_tokens / total_sec if approx_tokens > 0 else 0.0

    return BenchResult(
        model=model,
        run=run_idx,
        ttft_sec=round(ttft, 3),
        total_sec=round(total_sec, 3),
        approx_tokens=approx_tokens,
        tokens_per_sec=round(tps, 2),
    )


def format_markdown(sys_info: SystemInfo, results: list[BenchResult]) -> str:
    ram_str = f"{sys_info.ram_gb} GB" if sys_info.ram_gb is not None else "unknown"
    avg_ttft = sum(r.ttft_sec for r in results) / len(results)
    avg_tps = sum(r.tokens_per_sec for r in results) / len(results)
    avg_total = sum(r.total_sec for r in results) / len(results)

    lines = [
        f"System: {sys_info.os_name} | Arch: {sys_info.cpu_arch} | Cores: {sys_info.cpu_cores} | RAM: {ram_str}",
        "",
        "| Run | Model | TTFT (s) | Total (s) | Tokens | Tokens/sec |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| {r.run} | {r.model} | {r.ttft_sec:.3f} | {r.total_sec:.3f} | {r.approx_tokens} | {r.tokens_per_sec:.2f} |"
        )
    lines.append(
        f"| **Avg** | **{results[0].model}** | **{avg_ttft:.3f}** | **{avg_total:.3f}** | - | **{avg_tps:.2f}** |"
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm-bench-cpu",
        description="Benchmark local OpenAI-compatible LLM endpoints on CPU.",
    )
    parser.add_argument(
        "--endpoint",
        default="http://127.0.0.1:8080/v1/chat/completions",
        help="OpenAI-compatible chat completions URL.",
    )
    parser.add_argument(
        "--model",
        default="local-model",
        help="Model name to send in the request payload.",
    )
    parser.add_argument(
        "--prompt",
        default="Explain recursion in three short sentences.",
        help="Prompt used for benchmarking.",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=64,
        help="Maximum tokens to generate per run.",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=3,
        help="Number of benchmark runs.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="HTTP request timeout in seconds.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON instead of Markdown.",
    )
    parser.add_argument(
        "--provider",
        choices=["auto", "ollama", "lmstudio", "custom"],
        default="auto",
        help="Target local runtime: auto, ollama, lmstudio, or custom.",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Run a synthetic local benchmark without calling an HTTP server.",
    )
    return parser


def _fetch_models(url: str, key: str) -> list[str]:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            items = data.get(key, [])
            field = "name" if key == "models" else "id"
            return [str(item[field]) for item in items if isinstance(item, dict) and item.get(field)]
    except Exception:
        return []


def _choose_model(models: list[str], default_model: str, requested_model: str) -> str:
    if requested_model != "local-model":
        return requested_model
    if not models:
        return default_model
    if len(models) == 1 or not sys.stdin.isatty():
        return models[0]
    print("Available models:")
    for idx, name in enumerate(models, start=1):
        print(f"  {idx}. {name}")
    choice = input(f"Select model [1-{len(models)}] (Enter for 1): ").strip()
    if choice.isdigit() and 1 <= int(choice) <= len(models):
        return models[int(choice) - 1]
    return models[0]


def _probe_local_server(provider: str = "auto") -> Optional[tuple[str, str, list[str]]]:
    """Auto-detect Ollama, LM Studio, or generic OpenAI-compatible local endpoints."""
    candidates = [
        ("ollama", "http://127.0.0.1:11434/v1/chat/completions", "http://127.0.0.1:11434/api/tags", "models", "llama3"),
        ("lmstudio", "http://127.0.0.1:1234/v1/chat/completions", "http://127.0.0.1:1234/v1/models", "data", "local-model"),
        ("custom", "http://127.0.0.1:8080/v1/chat/completions", "http://127.0.0.1:8080/v1/models", "data", "local-model"),
    ]
    for name, chat_url, models_url, key, default_model in candidates:
        if provider != "auto" and name != provider:
            continue
        models = _fetch_models(models_url, key)
        if models:
            return chat_url, default_model, models
    return None


def main() -> int:
    _configure_utf8()
    args = build_parser().parse_args()

    if args.runs < 1:
        print("Error: --runs must be >= 1.", file=sys.stderr)
        return 2

    use_mock = args.mock
    endpoint = args.endpoint
    model = args.model

    if not use_mock and args.provider != "custom" and endpoint == "http://127.0.0.1:8080/v1/chat/completions":
        detected = _probe_local_server(args.provider)
        if detected:
            endpoint, default_model, models = detected
            model = _choose_model(models, default_model, model)
            print(f"Detected server: {endpoint} (model: {model})\n")
        else:
            print("No Ollama/LM Studio server detected. Running mock mode.\n")
            use_mock = True

    sys_info = get_system_info()
    results: list[BenchResult] = []

    for i in range(1, args.runs + 1):
        try:
            if use_mock:
                res = run_single_mock(model, i, args.max_tokens)
            else:
                res = run_single_http(
                    endpoint=endpoint,
                    model=model,
                    prompt=args.prompt,
                    max_tokens=args.max_tokens,
                    run_idx=i,
                    timeout=args.timeout,
                )
            results.append(res)
        except urllib.error.URLError as exc:
            print(f"Error connecting to {endpoint}: {exc}", file=sys.stderr)
            return 1

    if args.json:
        print(
            json.dumps(
                {
                    "system": asdict(sys_info),
                    "results": [asdict(r) for r in results],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(format_markdown(sys_info, results))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
