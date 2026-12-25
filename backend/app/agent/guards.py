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


_CHECKOUT = re.compile(
    r"(?:(?:please|pls|ab|bas|now) )?(?:(?:place (?:(?:my|the) )?order)|check ?out|"
    r"(?:(?:mera|my) )?order (?:place )?(?:kar ?do|karo|kar dijiye))(?: (?:now|please|pls))?")
_CHANGE = re.compile(r"\b(?:add|get|want|order|remove|make|swap|change|replace|chahiye|daal\w*|hata\w*|badal\w*)\b", re.I)


def is_checkout(text: str) -> bool:
    """The message only asks to order what is in the cart, at most after stating an allergy or diet.

    Anything that could also change the cart is left to the AI."""
    parts = [p for p in re.split(r"[.!?;\n।]+", text) if p.strip()]
    if not parts or not _CHECKOUT.fullmatch(normalise(parts[-1])):
        return False
    return all((extract_allergens(p) or extract_diet(p)) and not _CHANGE.search(p) for p in parts[:-1])


_AFTER = r"(?!\d)(?!\s*(?:min|mins|minute|minutes|hr|hrs|hour|hours|km|%|people|persons))"
_BEFORE = re.compile(
    r"(?:₹|rs\.?|inr|rupees?|under|below|within|upto|up to|budget(?:\s+(?:is|of|to))?|max(?:imum)?|limit(?:\s+of)?)"
    r"\s*:?\s*(\d[\d,]*)" + _AFTER, re.I)
_TRAILING = re.compile(r"(\d[\d,]*)\s*(?:₹|rs\b|rupees?|rupaye|inr|(?:ke\s+)?andar\b|se\s+kam\b)", re.I)


def extract_budget(text: str) -> int | None:
    """A rupee limit the customer wrote, e.g. 'under ₹300' or 'budget 900'. The last one wins."""
    found = [(m.start(), m.group(1)) for pattern in (_BEFORE, _TRAILING) for m in pattern.finditer(text)]
    if not found:
        return None
    value = int(max(found)[1].replace(",", ""))
    return value if value > 0 else None


_WORD = r"(?:peanuts?|dairy|milk|lactose|gluten|soya?|tree[ _-]?nuts?|nuts?|eggs?|shellfish)"
_LIST = rf"{_WORD}(?:(?:\s*,\s*|\s+(?:and|or|aur)\s+){_WORD})*"
_AVOID = [re.compile(p, re.I) for p in (
    rf"\b(?:no|without|avoid|bina|allergic\s+to|allergy\s+to|"
    rf"(?:can[’']?t|cannot|can\s+not|don[’']?t|do\s+not)\s+(?:eat|have|add|take))\s+(?:any\s+)?({_LIST})\b",
    rf"\b({_LIST})(?:[\s-]+(?:free|intolerant|intolerance)\b|(?:\s+se)?\s+allerg(?:y|ic)\b|\s+(?:nahi|nahin|mat)\b)",
)]
_NAMES = {"peanut": ["peanut"], "dairy": ["dairy"], "milk": ["dairy"], "lactose": ["dairy"], "gluten": ["gluten"],
          "soy": ["soy"], "soya": ["soy"], "treenut": ["tree_nut"], "nut": ["peanut", "tree_nut"],
          "egg": ["egg"], "shellfish": ["shellfish"]}


def extract_allergens(text: str) -> set[str]:
    """Allergens the customer asked to avoid. Errs on the side of blocking."""
    found = set()
    for pattern in _AVOID:
        for match in pattern.finditer(text):
            for word in re.findall(_WORD, match.group(1), re.I):
                key = re.sub(r"[ _-]", "", word.lower())
                found.update(_NAMES.get(key) or _NAMES[key.rstrip("s")])
    return found


def extract_diet(text: str) -> str | None:
    """A stricter diet the customer wrote in chat: 'jain' or 'veg'. It can never loosen the profile."""
    if re.search(r"\bjain\b", text, re.I):
        return "jain"
    # "veg biryani" names a dish; only a statement about the person or meal restricts the chat.
    if re.search(r"(?<!non )(?<!non-)\b(?:vegetarian|shakahari|(?:i\s*am|i'?m|main)\s+(?:pure\s+)?veg|"
                 r"(?:pure|only)\s+veg|veg\s+(?:only|hoon|hu))\b", text, re.I):
        return "veg"
    return None
