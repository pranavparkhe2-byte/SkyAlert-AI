from app.services.weather_formatter import format_weather, format_forecast


def test_format_weather_contains_current_conditions():
    weather = {
        "current": {
            "time": "2026-12-24T10:00",
            "temperature_2m": 28,
            "apparent_temperature": 30,
            "relative_humidity_2m": 60,
            "wind_speed_10m": 15,
            "weather_code": 2,
        },
        "daily": {
            "temperature_2m_max": [32],
            "temperature_2m_min": [20],
            "precipitation_probability_max": [60],
            "sunrise": ["2026-12-24T06:45"],
            "sunset": ["2026-12-24T18:10"],
        },
    }

    result = format_weather("Pune", "India", weather)

    assert "Pune, India" in result
    assert "28°C" in result
    assert "30°C" in result
    assert "60%" in result
    assert "Partly Cloudy" in result
    assert "32°C" in result
    assert "20°C" in result


def test_format_forecast_contains_hourly_weather():
    weather = {
        "current": {"time": "2026-12-24T10:00"},
        "hourly": {
            "time": [
                "2026-12-24T09:00",
                "2026-12-24T10:00",
                "2026-12-24T11:00",
            ],
            "temperature_2m": [25, 28, 29],
            "precipitation_probability": [10, 60, 70],
            "relative_humidity_2m": [50, 60, 65],
            "wind_speed_10m": [10, 15, 18],
            "weather_code": [0, 2, 61],
        },
    }

    result = format_forecast("Pune", "India", weather)

    assert "Pune, India" in result
    assert "28°C" in result
    assert "29°C" in result
    assert "Partly Cloudy" in result
    assert "Slight Rain" in result
    assert "25°C" not in result


def test_unknown_weather_code_uses_unknown_label():
    weather = {
        "current": {
            "time": "2026-12-24T10:00",
            "temperature_2m": 28,
            "apparent_temperature": 30,
            "relative_humidity_2m": 60,
            "wind_speed_10m": 15,
            "weather_code": 999,
        },
        "daily": {
            "temperature_2m_max": [32],
            "temperature_2m_min": [20],
            "precipitation_probability_max": [10],
            "sunrise": ["2026-12-24T06:45"],
            "sunset": ["2026-12-24T18:10"],
        },
    }

    result = format_weather("Pune", "India", weather)

    assert "Unknown" in result
