"""Reservation slot filling: what we have, what is missing, what to ask next."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from parking_bot.reservation.validation import (
    FieldError,
    HoursLookup,
    normalise_car_number,
    normalise_name,
    parse_datetime,
    validate_period,
    validate_start,
)

FIELD_ORDER = ("first_name", "last_name", "car_number", "start_at", "end_at")

QUESTIONS = {
    "first_name": "What is your first name?",
    "last_name": "What is your last name?",
    "car_number": "What is the licence plate number of the car?",
    "start_at": "When would you like the reservation to start (date and time)?",
    "end_at": "When will you leave (date and time)?",
}


class ReservationExtraction(BaseModel):
    """Reservation details found in the user's latest message.

    Leave a field empty when the message does not state it. Never guess.
    """

    first_name: str | None = Field(default=None, description="Customer's first (given) name")
    last_name: str | None = Field(default=None, description="Customer's last (family) name")
    car_number: str | None = Field(default=None, description="Licence plate number of the car")
    start_at: str | None = Field(
        default=None,
        description="Start of the reservation as local ISO 8601 date-time, YYYY-MM-DDTHH:MM",
    )
    end_at: str | None = Field(
        default=None,
        description="End of the reservation as local ISO 8601 date-time, YYYY-MM-DDTHH:MM",
    )
    space_type: Literal["standard", "ev", "accessible"] | None = Field(
        default=None, description="Requested kind of space, only if the user names one"
    )


class ReservationDraft(BaseModel):
    """Validated values collected so far."""

    first_name: str | None = None
    last_name: str | None = None
    car_number: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    space_type: Literal["standard", "ev", "accessible"] = "standard"

    def missing(self) -> list[str]:
        return [name for name in FIELD_ORDER if getattr(self, name) is None]

    @property
    def complete(self) -> bool:
        return not self.missing()

    def own_values(self) -> list[str]:
        """The user's own values, ok to echo back unmasked."""
        return [v for v in (self.first_name, self.last_name, self.car_number) if v]


def apply_extraction(
    draft: ReservationDraft,
    extraction: ReservationExtraction,
    *,
    now: datetime,
    hours_for: HoursLookup,
    max_days: int = 30,
) -> tuple[ReservationDraft, list[str]]:
    """Merge extracted values into the draft.

    Invalid values are skipped and returned as error messages.
    """
    updated = draft.model_copy()
    errors: list[str] = []

    for name, normalise in (
        ("first_name", lambda v: normalise_name(v, "first name")),
        ("last_name", lambda v: normalise_name(v, "last name")),
        ("car_number", normalise_car_number),
        ("start_at", parse_datetime),
        ("end_at", parse_datetime),
    ):
        raw = getattr(extraction, name)
        if raw is None or not str(raw).strip():
            continue
        try:
            setattr(updated, name, normalise(str(raw)))
        except FieldError as error:
            errors.append(str(error))

    if extraction.space_type:
        updated.space_type = extraction.space_type

    try:
        if updated.start_at and updated.end_at:
            validate_period(
                updated.start_at, updated.end_at, now=now, hours_for=hours_for, max_days=max_days
            )
        elif updated.start_at:
            validate_start(updated.start_at, now=now, hours_for=hours_for)
    except FieldError as error:
        errors.append(str(error))
        # reset only what the user changed in this turn
        if extraction.end_at and not extraction.start_at:
            updated.end_at = None
        else:
            updated.start_at = None
            updated.end_at = None

    return updated, errors


def next_question(draft: ReservationDraft) -> str | None:
    missing = draft.missing()
    return QUESTIONS[missing[0]] if missing else None


def format_period(start_at: datetime, end_at: datetime) -> str:
    return f"{start_at:%A, %d %B %Y %H:%M} to {end_at:%A, %d %B %Y %H:%M}"


def summarise(draft: ReservationDraft) -> str:
    if not draft.complete:
        raise ValueError("Cannot summarise an incomplete reservation")
    return (
        "Please check your reservation:\n"
        f"- Name: {draft.first_name} {draft.last_name}\n"
        f"- Car number: {draft.car_number}\n"
        f"- Period: {format_period(draft.start_at, draft.end_at)}\n"
        f"- Space type: {draft.space_type}\n"
        "Shall I submit it? (yes / no)"
    )


_YES = re.compile(
    r"^\W*(?:yes|yep|yeah|y|ok|okay|sure|correct|confirm(?:ed)?|submit|go ahead|that'?s right|"
    r"right|так|да|підтверджую)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^\W*(?:no|nope|n|cancel|stop|abort|never ?mind|forget it|ні|нет|скасувати)\b",
    re.IGNORECASE,
)


def is_affirmative(message: str) -> bool:
    return bool(_YES.match(message.strip()))


def is_negative(message: str) -> bool:
    return bool(_NO.match(message.strip()))
