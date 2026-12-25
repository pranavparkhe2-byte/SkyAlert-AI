from app.alerts.alert_engine import evaluate_weather_alerts
import json

test_cases = {
    "Rain": {
        "current": {"temperature_2m": 30, "relative_humidity_2m": 70, "wind_speed_10m": 10, "weather_code": 2},
        "hourly": {"precipitation_probability": [70, 85, 40]}
    },
    "High Temperature": {
        "current": {"temperature_2m": 42, "relative_humidity_2m": 30, "wind_speed_10m": 10, "weather_code": 0},
        "hourly": {"precipitation_probability": [0, 0, 0]}
    },
    "Low Temperature": {
        "current": {"temperature_2m": 3, "relative_humidity_2m": 40, "wind_speed_10m": 5, "weather_code": 0},
        "hourly": {"precipitation_probability": [0, 0, 0]}
    },
    "High Humidity": {
        "current": {"temperature_2m": 25, "relative_humidity_2m": 90, "wind_speed_10m": 5, "weather_code": 2},
        "hourly": {"precipitation_probability": [0, 0, 0]}
    },
    "High Wind": {
        "current": {"temperature_2m": 25, "relative_humidity_2m": 50, "wind_speed_10m": 60, "weather_code": 2},
        "hourly": {"precipitation_probability": [0, 0, 0]}
    },
    "Severe Weather": {
        "current": {"temperature_2m": 25, "relative_humidity_2m": 50, "wind_speed_10m": 10, "weather_code": 95},
        "hourly": {"precipitation_probability": [0, 0, 0]}
    }
}

for name, weather in test_cases.items():
    result = evaluate_weather_alerts(weather, "Test City", "Test Country")
    print(f"\n{name}: {result['alert_count']} alert(s)")
    for alert in result["alerts"]:
        print(f"  {alert['type']} | {alert['severity']}")
