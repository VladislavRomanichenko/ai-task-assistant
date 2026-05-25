#!/bin/sh
set -eu

MODEL="${OLLAMA_MODEL:-qwen2.5:7b}"

ollama serve &
OLLAMA_PID=$!

ATTEMPTS=0
until ollama list >/dev/null 2>&1; do
  ATTEMPTS=$((ATTEMPTS + 1))
  if [ "$ATTEMPTS" -gt 30 ]; then
    echo "Ollama API startup timed out"
    exit 1
  fi
  sleep 1
done

echo "Pulling Ollama model: $MODEL"
ollama pull "$MODEL"

wait "$OLLAMA_PID"
