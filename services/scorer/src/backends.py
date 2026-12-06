"""Model backends. Local GGUF via llama-cpp-python (lazy import so the service starts without it)."""
from __future__ import annotations

import os

_llm = {}


def model_path() -> str:
    return os.getenv("MODEL_PATH", "")


def local_available() -> bool:
    p = model_path()
    return bool(p) and os.path.exists(p)


def local_generate(messages: list[dict]) -> str:
    """Run the fine-tuned GGUF. Raises ImportError/RuntimeError if llama-cpp is not installed or load fails."""
    if "m" not in _llm:
        from llama_cpp import Llama  # lazy: not installed in the slim image
        _llm["m"] = Llama(model_path=model_path(), n_ctx=int(os.getenv("MODEL_CTX", "4096")), verbose=False)
    r = _llm["m"].create_chat_completion(messages=messages, max_tokens=200, temperature=0)
    return r["choices"][0]["message"]["content"]
