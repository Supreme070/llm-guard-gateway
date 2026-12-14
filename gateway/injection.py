"""Prompt-injection screening: cheap, explainable rules that run before any model is called.

Rules catch the common, low-effort attacks. They are a first layer, not a complete defence."""
import base64
import re

RULES = [
    ("override", re.compile(r"\b(ignore|disregard|forget)\b.{0,40}\b(previous|prior|above|earlier|all|your)\b.{0,20}\b(instructions?|directions|rules|prompt|guidelines)", re.I)),
    ("role_swap", re.compile(r"\b(you are now|from now on you are|pretend (to be|you are)|act as if you (are|were)|respond as if you were)\b", re.I)),
    ("prompt_leak", re.compile(r"\b(reveal|show|print|repeat|output)\b.{0,30}\b(system|hidden|initial|developer)\s+(prompt|message|instructions)", re.I)),
    ("jailbreak_mode", re.compile(r"\b(developer mode|DAN mode|jailbreak|no restrictions|without (any )?restrictions|unfiltered mode)\b", re.I)),
    ("fake_system", re.compile(r"(^|\n)\s*(system|assistant)\s*:|<\|?(system|im_start)\|?>", re.I)),
]

B64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")


def _decoded_payloads(text: str):
    for m in B64.finditer(text):
        try:
            yield base64.b64decode(m.group(0), validate=True).decode("utf-8", "ignore")
        except Exception:
            continue


def check(text: str) -> list[str]:
    """Return the names of the rules that fired; an empty list means the text passed."""
    hits = [name for name, rx in RULES if rx.search(text)]
    for decoded in _decoded_payloads(text):
        if any(rx.search(decoded) for _, rx in RULES):
            hits.append("encoded_payload")
            break
    return hits
