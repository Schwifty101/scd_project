#!/bin/sh
# restart the local stack in background (logs in logs/stack.out)
cd "$(dirname "$0")/.." || exit 1
pkill -f run_local_stack.py; pkill -f "uvicorn src.main:app"; pkill redis-server; sleep 2
nohup .venv/bin/python scripts/run_local_stack.py "$@" > logs/stack.out 2>&1 &
