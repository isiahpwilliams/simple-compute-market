"""Another party's text, made fit to show the seller."""

from __future__ import annotations


def printable(text: str, limit: int = 300) -> str:
    """``text`` on one line, with nothing a terminal would act on.

    It is shown for the seller to judge, so it must not be able to draw a line
    of its own, such as another key.
    """
    shown = "".join(character if character.isprintable() else " " for character in text)
    return shown if len(shown) <= limit else shown[:limit] + "…"
