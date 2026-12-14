"""PII redaction: replace personal data with numbered placeholders before text leaves the network."""
import re
from dataclasses import dataclass, field

PATTERNS = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){12,18}\d\b")),
    # Bare 11-digit numbers not starting with 0 (BVN/NIN style); local phone numbers start with 0.
    ("NATIONAL_ID", re.compile(r"\b[1-9]\d{10}\b")),
    ("PHONE", re.compile(r"(?<![\w+])(?<!\d[\s-])(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?)\d{3,4}[\s-]?\d{3,4}\b(?![\s-]?\d)")),
    ("IP", re.compile(r"\b(?:10|127|172\.(?:1[6-9]|2\d|3[01])|192\.168)(?:\.\d{1,3}){2,3}\b")),
]


def luhn_ok(digits: str) -> bool:
    nums = [int(d) for d in digits][::-1]
    total = sum(n if i % 2 == 0 else (n * 2 - 9 if n * 2 > 9 else n * 2) for i, n in enumerate(nums))
    return total % 10 == 0


@dataclass
class Redactor:
    """One Redactor per request, so the same value always maps to the same placeholder."""
    mapping: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)

    def _token(self, kind: str, value: str) -> str:
        if value not in self.mapping:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            self.mapping[value] = f"[{kind}_{self.counts[kind]}]"
        return self.mapping[value]

    def redact(self, text: str) -> str:
        for kind, rx in PATTERNS:
            def repl(m, kind=kind):
                raw = m.group(0)
                if kind == "CARD":
                    digits = re.sub(r"\D", "", raw)
                    if not (13 <= len(digits) <= 19 and luhn_ok(digits)):
                        return raw
                if kind == "PHONE" and len(re.sub(r"\D", "", raw)) < 10:
                    return raw
                return self._token(kind, raw)
            text = rx.sub(repl, text)
        return text
