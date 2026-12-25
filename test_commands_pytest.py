import pytest

from app.services.command_service import parse_command


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Weather Pune", {
            "command": "weather",
            "location": "Pune",
        }),
        ("Forecast London", {
            "command": "forecast",
            "location": "London",
        }),
        ("Rain alert Delhi", {
            "command": "rain_alert",
            "location": "Delhi",
        }),
        ("Compare Pune and Mumbai", {
            "command": "compare",
            "location1": "Pune",
            "location2": "Mumbai",
        }),
        ("Help", {
            "command": "help",
        }),
        ("", {
            "command": "invalid",
            "message": "Empty command",
        }),
        ("Hello", {
            "command": "invalid",
            "message": "Unknown command. Type Help to see available commands.",
        }),
    ],
)
def test_parse_command(message, expected):
    assert parse_command(message) == expected


def test_command_is_case_insensitive():
    assert parse_command("wEaThEr Pune") == {
        "command": "weather",
        "location": "Pune",
    }


def test_command_strips_outer_whitespace():
    assert parse_command("  Forecast London  ") == {
        "command": "forecast",
        "location": "London",
    }
