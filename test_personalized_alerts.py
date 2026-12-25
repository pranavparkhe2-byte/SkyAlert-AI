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

user_a = {
    **base_preferences,
    "rain_probability_threshold": 40,
}

user_b = {
    **base_preferences,
    "rain_probability_threshold": 80,
}

user_a_rain_disabled = {
    **user_a,
    "rain_alerts": False,
}

result_a = evaluate_personalized_weather_alerts(
    weather, "Mumbai", "India", user_a
)

result_b = evaluate_personalized_weather_alerts(
    weather, "Mumbai", "India", user_b
)

result_a_disabled = evaluate_personalized_weather_alerts(
    weather, "Mumbai", "India", user_a_rain_disabled
)

test_1 = any(a["type"] == "rain" for a in result_a["alerts"])
test_2 = not any(a["type"] == "rain" for a in result_b["alerts"])
test_3 = not any(a["type"] == "rain" for a in result_a_disabled["alerts"])

print("Scenario 1 - User A rain alert:", "PASS" if test_1 else "FAIL")
print("Scenario 2 - User B no rain alert:", "PASS" if test_2 else "FAIL")
print("Scenario 3 - User A rain disabled:", "PASS" if test_3 else "FAIL")

print("\nTotal:", sum([test_1, test_2, test_3]), "/ 3 passed")

if not all([test_1, test_2, test_3]):
    raise SystemExit("Personalized alert tests failed.")
