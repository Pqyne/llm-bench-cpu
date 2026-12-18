# llm-bench-cpu

Benchmarks local LLM servers on CPU and prints a Markdown or JSON table (`TTFT`, total latency, `tokens/sec`).

## Usage

### Windows
Double-click `bench.bat`.

### CLI
```bash
# Auto-detect local server (ports 8080, 11434, 1234) or fall back to mock mode
python bench.py

# Custom server and model
python bench.py --endpoint http://127.0.0.1:8080/v1/chat/completions --model qwen2.5-1.5b --runs 5

# JSON output
python bench.py --json
```

## Requirements
- Python 3.9+

## License
MIT
