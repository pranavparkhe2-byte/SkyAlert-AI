from app.alerts.alert_engine import evaluate_personalized_weather_alerts


weather = {
    "current": {
        "temperature_2m": 28,
        "relative_humidity_2m": 60,
        "wind_speed_10m": 15,
        "weather_code": 2,
    },
    "hourly": {
        "precipitation_probability": [60, 45, 30],
    },
}

base_preferences = {
    "rain_alerts": True,
    "temperature_alerts": True,
    "severe_weather_alerts": True,
    "humidity_alerts": True,
    "wind_alerts": True,
    "rain_probability_threshold": 60,
    "high_temperature_threshold": 40,
    "low_temperature_threshold": 5,
    "humidity_threshold": 85,
    "wind_speed_threshold": 50,
}


def test_user_a_receives_rain_alert():
    preferences = {
        **base_preferences,
        "rain_probability_threshold": 40,
    }

    result = evaluate_personalized_weather_alerts(
        weather, "Mumbai", "India", preferences
    )

    assert any(alert["type"] == "rain" for alert in result["alerts"])


def test_user_b_does_not_receive_rain_alert():
    preferences = {
        **base_preferences,
        "rain_probability_threshold": 80,
    }

    result = evaluate_personalized_weather_alerts(
        weather, "Mumbai", "India", preferences
    )

    assert not any(alert["type"] == "rain" for alert in result["alerts"])


def test_disabled_rain_alert_is_not_generated():
    preferences = {
        **base_preferences,
        "rain_probability_threshold": 40,
        "rain_alerts": False,
    }

    result = evaluate_personalized_weather_alerts(
        weather, "Mumbai", "India", preferences
    )

    assert not any(alert["type"] == "rain" for alert in result["alerts"])
