# llm-bench-cpu

Benchmarks local OpenAI-compatible LLM endpoints on CPU and outputs Markdown or JSON tables (`TTFT`, total latency, approximate `tokens/sec`).

## Usage

### Windows
Run `bench.bat` for a quick mock run.

### CLI
```bash
# Synthetic test without a running server
python bench.py --mock

# Benchmark a local server (llama.cpp, candle server, Ollama OpenAI API)
python bench.py --endpoint http://127.0.0.1:8080/v1/chat/completions --model qwen2.5-1.5b --runs 5

# JSON output
python bench.py --mock --json
```

## Requirements
- Python 3.9+

## License
MIT
