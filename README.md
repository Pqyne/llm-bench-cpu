# llm-bench-cpu

Benchmarks **Ollama** and **LM Studio** (or any OpenAI-compatible local server) on CPU and prints a Markdown or JSON table (`TTFT`, total latency, `tokens/sec`).

## Supported runtimes
| Runtime | Default Port | Models Endpoint | Chat Endpoint |
| --- | ---: | --- | --- |
| Ollama | `11434` | `/api/tags` | `/v1/chat/completions` |
| LM Studio | `1234` | `/v1/models` | `/v1/chat/completions` |
| Custom (llama.cpp, etc.) | `8080` | `/v1/models` | `/v1/chat/completions` |

## Usage

### Windows
Double-click `bench.bat`.

### CLI
```bash
# Auto-detect Ollama (11434) or LM Studio (1234), list models, or fall back to mock
python bench.py

# Ollama
python bench.py --provider ollama

# LM Studio
python bench.py --provider lmstudio

# Custom server and model
python bench.py --provider custom --endpoint http://127.0.0.1:8080/v1/chat/completions --model qwen2.5-1.5b --runs 5

# JSON output
python bench.py --json
```

## Requirements
- Python 3.9+

## License
MIT
