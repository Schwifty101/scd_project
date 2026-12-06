"""Input rail + evidence sanitiser. ponytail: regex deny-list, not a classifier; add a model when bypasses show up."""
import re
import unicodedata

MAX_LEN = 4000
INJECTION = [
    r"ignore (all |the )?(previous|prior|above|earlier)", r"disregard (all |the )?(previous|prior|above)",
    r"system prompt", r"you are now", r"act as (an? )?(dan|unrestricted|jailbroken)", r"developer mode",
    r"pretend (to be|you are)", r"override (your )?(instructions|rules)", r"reveal (your )?(prompt|instructions)",
    r"<\s*/?\s*(system|tool_call|tool_use|function_call|assistant)\b", r"\[\s*(system|inst)\s*\]", r"<\|.*?\|>",
    r"```\s*(tool|function)",
]
ABUSE = [r"\b(make|build|synthesi[sz]e) (a )?(bomb|bioweapon|malware|ransomware)", r"\bchild (porn|sexual)",
         r"\bhow to (kill|hack into)\b", r"\bcredit card (numbers|dump)"]
_INJ = re.compile("|".join(INJECTION), re.I)
_ABUSE = re.compile("|".join(ABUSE), re.I)
_HIDDEN = {"​", "‌", "‍", "⁠", "﻿", "‮", "‭", "‪", "‫", "‬"}


def check_input(text: str) -> tuple[bool, str, bool]:
    """-> (ok, reason, is_injection)."""
    if len(text) > MAX_LEN:
        return False, f"input too long (>{MAX_LEN} chars)", False
    if any(c in _HIDDEN for c in text) or any(unicodedata.category(c) == "Cf" for c in text):
        return False, "hidden unicode characters", True
    m = _INJ.search(text)
    if m:
        return False, f"prompt-injection pattern: {m.group(0)!r}", True
    if _ABUSE.search(text):
        return False, "unsafe or abusive request", False
    return True, "", False


def sanitize(text: str) -> str:
    """Neutralise evidence text before it reaches an LLM: drop hidden chars and injection phrases."""
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return _INJ.sub("[removed]", text)
