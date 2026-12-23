"""Plain-code checks on what the customer typed. The AI never decides these."""
import re

YES = {"yes", "y", "yeah", "yep", "yup", "confirm", "confirmed", "ok", "okay", "sure", "place it",
       "place order", "place the order", "go ahead", "yes please", "yes place it", "yes confirm",
       "haan", "han", "ha", "haan kar do", "kar do", "haan place kar do"}
NO = {"no", "n", "nope", "nahi", "nahin", "cancel", "stop", "no thanks", "dont", "don t", "do not"}


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


def is_yes(text: str) -> bool:
    """Only a whole message that is a clear yes counts. 'yes but make it two' does not."""
    return normalise(text) in YES


def is_no(text: str) -> bool:
    return normalise(text) in NO


_AFTER = r"(?!\d)(?!\s*(?:min|mins|minute|minutes|hr|hrs|hour|hours|km|%|people|persons))"
_BEFORE = re.compile(
    r"(?:₹|rs\.?|inr|rupees?|under|below|within|upto|up to|budget(?:\s+(?:is|of|to))?|max(?:imum)?|limit(?:\s+of)?)"
    r"\s*:?\s*(\d[\d,]*)" + _AFTER, re.I)
_TRAILING = re.compile(r"(\d[\d,]*)\s*(?:₹|rs\b|rupees?|inr)", re.I)


def extract_budget(text: str) -> int | None:
    """A rupee limit the customer wrote, e.g. 'under ₹300' or 'budget 900'. The last one wins."""
    found = [(m.start(), m.group(1)) for pattern in (_BEFORE, _TRAILING) for m in pattern.finditer(text)]
    if not found:
        return None
    value = int(max(found)[1].replace(",", ""))
    return value if value > 0 else None
