"""Safety rules. Every search and, later, every cart change goes through here."""

ALLERGENS = {"peanut", "dairy", "gluten", "soy", "tree_nut", "egg", "shellfish"}
ALIASES = {"peanuts": ["peanut"], "nuts": ["peanut", "tree_nut"], "tree_nuts": ["tree_nut"],
           "milk": ["dairy"], "eggs": ["egg"]}


def normalise_allergens(values: list[str]) -> list[str]:
    result = set()
    for value in values:
        key = value.strip().lower().replace(" ", "_")
        for name in ALIASES.get(key, [key]):
            # Fail closed: never accept an allergy that we cannot check.
            if name not in ALLERGENS:
                raise ValueError(f"unsupported allergen: {value}")
            result.add(name)
    return sorted(result)


def diet_allows(diet: str, dish) -> bool:
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    return diet == "nonveg"  # an unknown diet allows nothing


def is_safe(dish, user, extra_allergens: list[str] = []) -> bool:
    """extra_allergens can only add restrictions, never remove the profile's."""
    blocked = set(user.allergens) | set(extra_allergens)
    return diet_allows(user.diet, dish) and not blocked & set(dish.allergens)
