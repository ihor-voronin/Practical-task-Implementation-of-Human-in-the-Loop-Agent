"""SQL-backed tools for the LLM: hours, prices, availability."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from langchain_core.tools import BaseTool, tool

from parking_bot.db import ParkingRepository

Clock = Callable[[], datetime]


def build_sql_tools(repository: ParkingRepository, clock: Clock) -> list[BaseTool]:
    @tool
    def get_working_hours() -> str:
        """Return the opening hours of the car park for every day of the week."""
        return "\n".join(
            f"{h.day_name}: {h.open_time}-{h.close_time}" for h in repository.get_working_hours()
        )

    @tool
    def get_prices() -> str:
        """Return the current parking tariffs and fees."""
        return "\n".join(
            f"{p.tariff}: {p.amount:g} {p.currency} per {p.unit} ({p.description})"
            for p in repository.get_prices()
        )

    @tool
    def check_availability(start_at: str | None = None, end_at: str | None = None) -> str:
        """Return the number of free parking spaces per type for a period.

        Args:
            start_at: Start as local ISO 8601 date-time (YYYY-MM-DDTHH:MM). Defaults to now.
            end_at: End as local ISO 8601 date-time. Defaults to one hour after the start.
        """
        try:
            start = datetime.fromisoformat(start_at) if start_at else clock()
            end = datetime.fromisoformat(end_at) if end_at else start + timedelta(hours=1)
        except ValueError:
            return "Error: dates must be ISO 8601 date-times such as 2030-05-06T10:00."
        start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)
        if start >= end:
            return "Error: the start must be before the end."

        totals = repository.count_spaces()
        free = repository.count_available(start, end)
        lines = [f"Free spaces from {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}:"]
        lines += [f"{kind}: {free[kind]} of {totals[kind]}" for kind in sorted(totals)]
        lines.append(f"total: {sum(free.values())} of {sum(totals.values())}")
        return "\n".join(lines)

    return [get_working_hours, get_prices, check_availability]
