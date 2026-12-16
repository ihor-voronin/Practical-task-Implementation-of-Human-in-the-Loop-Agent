from datetime import datetime

from conftest import NOW
from parking_bot.tools import build_sql_tools


def _tools(repo):
    return {tool.name: tool for tool in build_sql_tools(repo, lambda: NOW)}


def test_tool_names_and_descriptions(repo):
    tools = _tools(repo)

    assert set(tools) == {"get_working_hours", "get_prices", "check_availability"}
    assert all(tool.description for tool in tools.values())


def test_working_hours_tool_lists_every_day(repo):
    text = _tools(repo)["get_working_hours"].invoke({})

    assert "Monday: 06:00-23:00" in text
    assert "Sunday: 08:00-22:00" in text


def test_prices_tool_formats_amounts(repo):
    text = _tools(repo)["get_prices"].invoke({})

    assert "hourly: 40 UAH per hour" in text
    assert "monthly: 4500 UAH per month" in text


def test_availability_defaults_to_now(repo):
    text = _tools(repo)["check_availability"].invoke({})

    assert "from 2030-05-01 12:00 to 2030-05-01 13:00" in text
    assert "total: 60 of 60" in text


def test_availability_reflects_reservations(repo):
    repo.create_reservation(
        first_name="Olena",
        last_name="Koval",
        car_number="AA1234BB",
        start_at=datetime(2030, 5, 6, 10, 0),
        end_at=datetime(2030, 5, 6, 18, 0),
        space_type="ev",
    )

    text = _tools(repo)["check_availability"].invoke(
        {"start_at": "2030-05-06T12:00", "end_at": "2030-05-06T13:00"}
    )

    assert "ev: 5 of 6" in text
    assert "total: 59 of 60" in text


def test_availability_reports_bad_input_instead_of_raising(repo):
    tool = _tools(repo)["check_availability"]

    assert tool.invoke({"start_at": "tomorrow"}).startswith("Error")
    assert tool.invoke({"start_at": "2030-05-06T12:00", "end_at": "2030-05-06T11:00"}).startswith(
        "Error"
    )
