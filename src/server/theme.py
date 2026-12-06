"""Which visual theme the pages use: "christmas" in December, "classic" otherwise."""

import datetime

THEMES = ("classic", "christmas")


def pick_theme(setting: str = "auto", today: datetime.date | None = None) -> str:
    """setting: "auto" (decide by date), or a theme name to force it."""
    if setting in THEMES:
        return setting
    today = today or datetime.date.today()
    return "christmas" if today.month == 12 else "classic"
