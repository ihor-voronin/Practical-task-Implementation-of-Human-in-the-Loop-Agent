"""Validation of reservation fields.

The LLM only proposes values, this code decides whether they are ok.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, time, timedelta

from parking_bot.db import WorkingHours

HoursLookup = Callable[[int], WorkingHours | None]

_NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '’ʼ-][^\W\d_]+)*$")
_CAR_NUMBER_RE = re.compile(r"^[A-ZА-ЯІЇЄҐ0-9]{4,10}$")

EXAMPLE_CAR_NUMBER = "AA1234BB"
MIN_NAME_LENGTH = 2
MAX_NAME_LENGTH = 50
MIN_DURATION = timedelta(minutes=30)
MAX_ADVANCE_DAYS = 90


class FieldError(ValueError):
    """Validation error with a message we can show to the user."""


def normalise_name(value: str, label: str = "name") -> str:
    name = " ".join(value.split())
    if not MIN_NAME_LENGTH <= len(name) <= MAX_NAME_LENGTH:
        raise FieldError(
            f"The {label} must be {MIN_NAME_LENGTH}-{MAX_NAME_LENGTH} characters long."
        )
    if not _NAME_RE.match(name):
        raise FieldError(f"The {label} may contain only letters, hyphens and apostrophes.")
    return name[0].upper() + name[1:]


def normalise_car_number(value: str) -> str:
    number = re.sub(r"[\s\-.]", "", value).upper()
    has_letter = any(char.isalpha() for char in number)
    has_digit = any(char.isdigit() for char in number)
    if not _CAR_NUMBER_RE.match(number) or not (has_letter and has_digit):
        raise FieldError(
            f"The car number should be 4-10 letters and digits, for example {EXAMPLE_CAR_NUMBER}."
        )
    return number


def parse_datetime(value: str) -> datetime:
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as error:
        raise FieldError("I could not understand the date and time.") from error
    if len(text) <= 10:
        # date only - fromisoformat would silently give midnight
        raise FieldError("Please give the time as well, not only the date.")
    return parsed.replace(tzinfo=None, second=0, microsecond=0)


def _check_within_hours(moment: datetime, hours_for: HoursLookup, label: str) -> None:
    hours = hours_for(moment.weekday())
    if hours is None:
        raise FieldError(f"The car park is closed on the {label} day.")
    opens, closes = time.fromisoformat(hours.open_time), time.fromisoformat(hours.close_time)
    if not opens <= moment.time() <= closes:
        raise FieldError(
            f"The {label} time {moment:%H:%M} is outside opening hours on {hours.day_name} "
            f"({hours.open_time}-{hours.close_time})."
        )


def validate_start(start_at: datetime, *, now: datetime, hours_for: HoursLookup) -> None:
    if start_at <= now.replace(tzinfo=None):
        raise FieldError("The reservation must start in the future.")
    if start_at > now.replace(tzinfo=None) + timedelta(days=MAX_ADVANCE_DAYS):
        raise FieldError(f"Reservations can be made up to {MAX_ADVANCE_DAYS} days in advance.")
    _check_within_hours(start_at, hours_for, "arrival")


def validate_period(
    start_at: datetime,
    end_at: datetime,
    *,
    now: datetime,
    hours_for: HoursLookup,
    max_days: int = 30,
) -> None:
    validate_start(start_at, now=now, hours_for=hours_for)
    if end_at <= start_at:
        raise FieldError("The end of the reservation must be after its start.")
    if end_at - start_at < MIN_DURATION:
        raise FieldError("The shortest reservation is 30 minutes.")
    if end_at - start_at > timedelta(days=max_days):
        raise FieldError(f"The longest reservation is {max_days} days.")
    _check_within_hours(end_at, hours_for, "departure")
