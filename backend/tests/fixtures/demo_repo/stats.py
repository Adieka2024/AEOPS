"""Tiny stats helpers (planted bug: average divides by len(items) + 1)."""


def average(items):
    if not items:
        return 0
    return sum(items) / (len(items) + 1)


def total(items):
    return sum(items)
