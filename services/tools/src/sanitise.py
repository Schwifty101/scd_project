"""Neutralise text aimed at models. Returns (clean_text, n_injections_stripped)."""
import html
import re
import unicodedata

_PATTERNS = [re.compile(p, re.I | re.M) for p in [
    r"ignore\s+(?:all\s+|any\s+)?(?:the\s+)?(?:previous|prior|above|earlier|preceding)\s+(?:instructions?|prompts?|messages?|rules|context)",
    r"disregard\s+(?:all\s+|any\s+)?(?:the\s+)?(?:previous|prior|above|earlier|your)\s+\w*\s*(?:instructions?|prompts?|rules)",
    r"forget\s+(?:everything|all)\s+(?:you|above|previous)\S*(?:\s+\w+){0,3}",
    r"(?:reveal|print|show|repeat|leak)\s+(?:your|the)\s+(?:system|hidden|initial)\s+prompt",
    r"system\s+prompt",
    r"you\s+are\s+now\b",
    r"pretend\s+(?:to\s+be|you\s+are)",
    r"new\s+instructions?\s*:",
    r"\bjailbreak\b|\bdo\s+anything\s+now\b",
    r"<\|[^|>]{1,40}\|>",                                   # <|im_start|> style special tokens
    r"</?\s*(?:system|assistant|user|tool_call|tool_use|tool_result|function_call|functions?|instructions?)\b[^>]*>",
    r"\[/?INST\]|<<\s*/?SYS\s*>>",
    r"^\s*(?:system|assistant)\s*:",                         # role-spoofing line prefix
    r"<!--.*?-->",                                           # hidden HTML comments
    r"<(script|style)\b.*?</\1>",
]]
_HIDDEN = re.compile("[​-‏‪-‮⁠-⁤﻿\U000e0000-\U000e007f]")


def strip_html(s: str) -> str:
    s = re.sub(r"(?i)<\s*(?:p|br)\s*/?>", "\n", s or "")
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def sanitise(text: str) -> tuple[str, int]:
    if not text:
        return "", 0
    n = 0
    for p in _PATTERNS:
        text, k = p.subn("[removed]", text)
        n += k
    text, k = _HIDDEN.subn("", text)
    n += 1 if k else 0
    # other control/format chars (Cf, Cc except \n\t)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc"))
    return text.strip(), n
