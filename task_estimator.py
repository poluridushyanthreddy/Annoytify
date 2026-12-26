import re


NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
QUANTITY = r"([1-9][0-9]{0,8}|" + "|".join(NUMBER_WORDS) + r")"
PROBLEM_TITLE = re.compile(rf"solve {QUANTITY} (?:[a-z-]+ )*problems?\b")
READING_TITLE = re.compile(rf"read {QUANTITY} pages?\b")
REVIEW_TITLE = re.compile(r"review (?:my )?notes\b")


def estimate_task_minutes(title: str) -> tuple[int, int] | None:
    """Return a rough (minimum, maximum) estimate in minutes, if recognized."""
    normalized_title = " ".join(title.lower().split())
    for pattern, minimum, maximum in (
        (PROBLEM_TITLE, 10, 20),
        (READING_TITLE, 2, 4),
    ):
        match = pattern.match(normalized_title)
        if match:
            quantity_text = match.group(1)
            quantity = int(quantity_text) if quantity_text.isdecimal() else NUMBER_WORDS[quantity_text]
            return quantity * minimum, quantity * maximum

    if REVIEW_TITLE.match(normalized_title):
        return 15, 30

    return None
