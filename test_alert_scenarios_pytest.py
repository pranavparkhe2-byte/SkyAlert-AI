import pytest

from app.alerts.alert_engine import evaluate_weather_alerts


@pytest.mark.parametrize(
    ("weather", "expected_type"),
    [
        (
            {
                "current": {
                    "temperature_2m": 30,
                    "relative_humidity_2m": 70,
                    "wind_speed_10m": 10,
                    "weather_code": 2,
                },
                "hourly": {"precipitation_probability": [70, 85, 40]},
            },
            "rain",
        ),
        (
            {
                "current": {
                    "temperature_2m": 42,
                    "relative_humidity_2m": 30,
                    "wind_speed_10m": 10,
                    "weather_code": 0,
                },
                "hourly": {"precipitation_probability": [0, 0, 0]},
            },
            "high_temperature",
        ),
        (
            {
                "current": {
                    "temperature_2m": 3,
                    "relative_humidity_2m": 40,
                    "wind_speed_10m": 5,
                    "weather_code": 0,
                },
                "hourly": {"precipitation_probability": [0, 0, 0]},
            },
            "low_temperature",
        ),
        (
            {
                "current": {
                    "temperature_2m": 25,
                    "relative_humidity_2m": 90,
                    "wind_speed_10m": 5,
                    "weather_code": 2,
                },
                "hourly": {"precipitation_probability": [0, 0, 0]},
            },
            "high_humidity",
        ),
        (
            {
                "current": {
                    "temperature_2m": 25,
                    "relative_humidity_2m": 50,
                    "wind_speed_10m": 60,
                    "weather_code": 2,
                },
                "hourly": {"precipitation_probability": [0, 0, 0]},
            },
            "high_wind",
        ),
        (
            {
                "current": {
                    "temperature_2m": 25,
                    "relative_humidity_2m": 50,
                    "wind_speed_10m": 10,
                    "weather_code": 95,
                },
                "hourly": {"precipitation_probability": [0, 0, 0]},
            },
            "severe_weather",
        ),
    ],
)
def test_weather_alert_scenario_generates_expected_alert(weather, expected_type):
    result = evaluate_weather_alerts(weather, "Test City", "Test Country")

    assert result["alert_count"] >= 1
    assert any(alert["type"] == expected_type for alert in result["alerts"])
