"""The credibility read on the specialists' side: the lookup, the words, the line.

``app/reports/credibility.py`` owns the rules and never touches a database, a
network or a page. This module is the wiring around it:

* it asks OpenStreetMap once for every spot that still needs a road answer
  (``road_presence_at``), and treats a failed lookup as "not checked";
* it reads the credibility stored with each report, and works out the ones
  saved before this check existed without writing anything back to them;
* it turns a read into the words the board shows, in both languages.

Nothing here decides that a report is fake. A read is a question put in front
of the specialist, next to the citizen check, and the report stays on the board
either way.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from app.i18n import t
from app.reporting import logic, osm_exposure
from app.reports import credibility
from app.reports import defects as defect_rules


def _road_at_point(point: Any) -> bool | None:
    """A second opinion from Nominatim: is this point on a mapped road?

    True when Nominatim names a highway class at the point, False when it names
    something else (a building, a square, the sea), None when it could not be
    asked. Used only to confirm an Overpass "no road here" before the page puts
    it in front of a specialist.
    """
    try:
        latitude = float(point[0])
        longitude = float(point[1])
    except (TypeError, ValueError, IndexError):
        return None
    try:
        return osm_exposure.road_class_at(latitude, longitude) is not None
    except Exception:  # a service that is down is not evidence
        return None


def road_presence_at(points: Sequence[Any], *, budget: float | None = None) -> list[bool | None]:
    """Is a drivable road mapped near each point? None where nobody could look.

    One Overpass query for the whole list, and never an exception: a service
    that is down leaves the place unchecked, which the page says out loud
    rather than counting as a signal. ``budget`` bounds the wait.

    A "no road here" answer is confirmed with a second service before it is
    kept, because a mirror that only carries one country's map answers "no
    road" for every point outside it, and a flag raised on that would be the
    app's mistake, not the citizen's. Two services have to agree that there is
    no road; when they disagree or the second one cannot be asked, the place
    counts as unchecked.
    """
    wanted = list(points)
    try:
        answers = list(osm_exposure.road_presence(wanted, budget=budget))
    except Exception:  # a broken lookup must never take the page down
        return [None] * len(wanted)
    confirmed: list[bool | None] = []
    for point, answer in zip(wanted, answers):
        if answer is not False:
            confirmed.append(answer)
            continue
        second = _road_at_point(point)
        confirmed.append(second)
    return confirmed


def _usable(assessment: Any) -> bool:
    return isinstance(assessment, Mapping) and assessment.get("level") in credibility.LEVEL_ORDER


def assessments_for(
    reports: Iterable[Mapping[str, Any]],
    *,
    images: Mapping[str, bytes] | None = None,
) -> dict[str, dict[str, Any]]:
    """The credibility read of every report, keyed by report ID.

    A report saved after this feature carries its read in the database and is
    used as it stands. A report saved before it has none, so the same rules run
    on what the row already holds (its coordinates, its note, its detections)
    plus its stored photo, and the result is shown without being written back:
    an old report is described, not edited.
    """
    rows = [dict(row) for row in reports or () if isinstance(row, Mapping)]
    if not rows:
        return {}
    pictures = images or {}

    hashes: dict[str, str | None] = {}
    for row in rows:
        report_id = str(row.get("report_id"))
        stored = row.get("photo_hash")
        if not stored:
            stored = credibility.perceptual_hash(pictures.get(report_id))
        hashes[report_id] = stored if isinstance(stored, str) else None

    unscored = [row for row in rows if not _usable(row.get("credibility"))]
    road_answers: dict[str, bool | None] = {}
    if unscored:
        points = [(row.get("latitude"), row.get("longitude")) for row in unscored]
        for row, answer in zip(unscored, road_presence_at(points)):
            road_answers[str(row.get("report_id"))] = answer

    reads: dict[str, dict[str, Any]] = {}
    for row in rows:
        report_id = str(row.get("report_id"))
        kept = row.get("credibility")
        if _usable(kept):
            reads[report_id] = dict(kept)
            continue
        subject = dict(row)
        subject["photo_hash"] = hashes.get(report_id)
        others = [
            {**other, "photo_hash": hashes.get(str(other.get("report_id")))}
            for other in rows
            if str(other.get("report_id")) != report_id
        ]
        reads[report_id] = credibility.assess(
            subject, others, on_a_road=road_answers.get(report_id)
        )
    return reads


def by_defect(
    reports: Iterable[Mapping[str, Any]], reads: Mapping[str, Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    """The read each defect is shown with: the worst one behind it.

    A defect groups the reports of one piece of damage, so the question the
    board asks is whether any report behind it deserves a second look. The
    report number travels with the answer, so a specialist can open the one
    that raised it.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in reports or ():
        if not isinstance(row, Mapping):
            continue
        defect_id = row.get("defect_id")
        read = reads.get(str(row.get("report_id")))
        if not defect_id or not _usable(read):
            continue
        item = dict(read)
        item["report_no"] = row.get("report_no")
        item["report_id"] = row.get("report_id")
        grouped.setdefault(str(defect_id), []).append(item)
    return {
        defect_id: read
        for defect_id, read in (
            (defect_id, credibility.worst(items)) for defect_id, items in grouped.items()
        )
        if read is not None
    }


# --- the words ------------------------------------------------------------
def level_word(level: Any, lang: str) -> str:
    """One word for a read: clear, worth a look, check first, or not scored."""
    if level == credibility.HIGH:
        return t("defects.cred.high", lang)
    if level == credibility.CHECK:
        return t("defects.cred.check", lang)
    if level == credibility.CLEAR:
        return t("defects.cred.clear", lang)
    return t("defects.cred.none", lang)


def _family_word(family: Any, lang: str) -> str:
    if family in defect_rules.FAMILY_SEVERITY:
        return t(f"defects.family.{family}", lang)
    return t("defects.family.unknown", lang)


def _said_word(said: Any, lang: str) -> str:
    """What the note named, in the reader's language."""
    if said == "none":
        return t("cred.said.none", lang)
    if said == "crack":
        return t("cred.said.crack", lang)
    return _family_word(said, lang)


def signal_text(signal: Mapping[str, Any], lang: str) -> str:
    """One signal as a sentence a specialist can act on."""
    key = signal.get("key")
    if key == credibility.PHOTO_REUSE:
        return t(
            "cred.signal.photo_reuse",
            lang,
            number=logic.ltr(logic.report_label(signal.get("report_no"))),
            km=f"{float(signal.get('meters') or 0) / 1000.0:.1f}",
        )
    if key == credibility.BURST:
        return t(
            "cred.signal.burst",
            lang,
            count=signal.get("count"),
            minutes=signal.get("minutes"),
        )
    if key == credibility.OFF_ROAD:
        return t("cred.signal.off_road", lang)
    if key == credibility.FAR_AWAY:
        return t("cred.signal.far_away", lang)
    if key == credibility.NOTE_CONTRADICTION:
        if signal.get("said") == "none":
            return t(
                "cred.signal.note_clean",
                lang,
                found=_family_word(signal.get("found"), lang),
            )
        return t(
            "cred.signal.note",
            lang,
            said=_said_word(signal.get("said"), lang),
            found=_family_word(signal.get("found"), lang),
        )
    return str(key or "")


def reasons(assessment: Mapping[str, Any], lang: str) -> str:
    """Everything that fired, joined into one line; the clean answer otherwise."""
    signals = [
        signal
        for signal in assessment.get("signals") or ()
        if isinstance(signal, Mapping) and signal.get("key")
    ]
    if not signals:
        return t("defects.cred.clean_reasons", lang)
    return " · ".join(signal_text(signal, lang) for signal in signals)


def unchecked_note(assessment: Mapping[str, Any], lang: str) -> str:
    """The checks that could not run, so an unchecked report is never read as clean."""
    checked = assessment.get("checked") if isinstance(assessment, Mapping) else None
    if not isinstance(checked, Mapping):
        return ""
    if checked.get("road") is None:
        return t("defects.cred.unchecked_road", lang)
    return ""


def line(assessment: Mapping[str, Any] | None, lang: str) -> str:
    """The line under a defect, in the same shape as the citizen check line."""
    if not _usable(assessment):
        return f"{t('defects.cred.none', lang)} · {t('defects.cred.none_hint', lang)}"
    text = t(
        "defects.cred.line",
        lang,
        level=level_word(assessment.get("level"), lang),
        number=logic.ltr(logic.report_label(assessment.get("report_no"))),
        reasons=reasons(assessment, lang),
    )
    extra = unchecked_note(assessment, lang)
    return f"{text} · {extra}" if extra else text


__all__ = [
    "assessments_for",
    "by_defect",
    "level_word",
    "line",
    "reasons",
    "road_presence_at",
    "signal_text",
    "unchecked_note",
]
