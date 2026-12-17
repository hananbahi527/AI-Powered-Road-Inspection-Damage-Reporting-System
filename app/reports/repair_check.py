"""Proof of repair: the citizen who reported says whether the fix held.

Every road-damage app stops at the report, including this one until now. A
specialist marking a defect ``fixed`` is the maintenance side saying the work
is done; the person who reported it is the only one who can say the damage is
gone from the street. This module is that second half: the question the
tracking page asks, the two answers, and what each answer does to the defect.

Rules, deliberately small and honest
------------------------------------
* Only a defect a specialist has marked ``fixed`` can be checked. There is
  nothing to confirm before that, and nothing to confirm once the defect is
  closed again.
* One report number answers once. The number is the citizen's only key, so the
  answer is stored against the defect and the number that gave it, and the same
  number is never asked twice.
* ``confirmed`` closes the defect (``fixed`` -> ``confirmed``); ``disputed``
  reopens it (``fixed`` -> ``assigned``), so a repair that did not hold does
  not sit there looking done. Both moves go through the same lifecycle rules
  as a specialist's move (``app/reports/defects.py``).
* Nothing here invents a notification: there is no SMS and no email. A defect
  whose reporter never comes back reads as unchecked, which is what it is.

The rules live here as plain functions, so the page and the database both ask
this module before anything is written, and the tests exercise them without a
database or a browser.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

CONFIRMED = "confirmed"
DISPUTED = "disputed"
ANSWERS: tuple[str, ...] = (CONFIRMED, DISPUTED)

# The status a specialist must have set before a citizen is asked anything.
FIX_MARKED_STATUS = "fixed"

# What each answer does to the defect. Both targets are moves the lifecycle
# already allows from ``fixed`` (see ``TRANSITIONS`` in app/reports/defects.py).
STATUS_FOR_ANSWER: dict[str, str] = {CONFIRMED: "confirmed", DISPUTED: "assigned"}


class CheckError(ValueError):
    """A citizen answer that must not be recorded.

    ``reason`` is a stable code the page can translate: ``not_marked`` (the
    defect is not marked fixed), ``already_answered`` (this report number has
    answered this defect already), ``unknown_answer`` or ``no_report``.
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


# --- reading the answers --------------------------------------------------
def _rows(checks: Iterable[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """Usable check rows, oldest first, whatever the caller passed in."""
    rows = [
        dict(row)
        for row in (checks or ())
        if isinstance(row, Mapping) and row.get("answer") in ANSWERS
    ]
    rows.sort(key=lambda row: str(row.get("at") or ""))
    return rows


def _number(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def latest(checks: Iterable[Mapping[str, Any]] | None) -> dict[str, Any] | None:
    """The most recent answer recorded against a defect, or None."""
    rows = _rows(checks)
    return rows[-1] if rows else None


def by_report(
    checks: Iterable[Mapping[str, Any]] | None, report_no: Any
) -> dict[str, Any] | None:
    """The answer this report number gave, or None when it has not answered."""
    number = _number(report_no)
    if number is None:
        return None
    for row in _rows(checks):
        if _number(row.get("report_no")) == number:
            return row
    return None


def marked_fixed(defect: Mapping[str, Any] | None) -> bool:
    """Whether a specialist has marked this defect fixed."""
    return isinstance(defect, Mapping) and defect.get("status") == FIX_MARKED_STATUS


def question(
    defect: Mapping[str, Any] | None,
    report_no: Any,
    checks: Iterable[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    """What the tracking page shows this report number about the repair.

    One of:

    ``{"state": "answered", "answer": ..., "at": ..., "report_no": ...}``
        this number has already answered; the page repeats it and asks nothing;
    ``{"state": "ask"}``
        the defect is marked fixed and this number has not answered yet;
    ``{"state": "not_marked"}``
        nobody has marked the defect fixed, so there is nothing to confirm.

    An answer already given is reported first, so a citizen who comes back
    after answering sees their own answer even though the defect has moved on
    to ``confirmed`` or back to ``assigned``.
    """
    answered = by_report(checks, report_no)
    if answered is not None:
        return {
            "state": "answered",
            "answer": answered["answer"],
            "at": str(answered.get("at") or ""),
            "report_no": _number(answered.get("report_no")),
        }
    if not marked_fixed(defect):
        return {"state": "not_marked"}
    return {"state": "ask"}


# --- recording an answer --------------------------------------------------
def status_after(answer: Any) -> str:
    """The status an answer moves the defect to; ``ValueError`` if unknown."""
    if answer not in ANSWERS:
        raise CheckError("unknown_answer", f"unknown answer {answer!r}")
    return STATUS_FOR_ANSWER[answer]


def check_answer(
    defect: Mapping[str, Any] | None,
    report_no: Any,
    checks: Iterable[Mapping[str, Any]] | None,
    answer: Any,
) -> None:
    """Raise :class:`CheckError` unless this answer may be recorded.

    Returns None when it may, so callers can use it as a guard before writing.
    """
    status_after(answer)
    if _number(report_no) is None:
        raise CheckError("no_report", "an answer needs the report number it came from")
    if by_report(checks, report_no) is not None:
        raise CheckError(
            "already_answered", "this report number has answered this defect already"
        )
    if not marked_fixed(defect):
        raise CheckError(
            "not_marked",
            "the defect is not marked fixed, so there is no repair to check",
        )


__all__ = [
    "ANSWERS",
    "CONFIRMED",
    "CheckError",
    "DISPUTED",
    "FIX_MARKED_STATUS",
    "STATUS_FOR_ANSWER",
    "by_report",
    "check_answer",
    "latest",
    "marked_fixed",
    "question",
    "status_after",
]
