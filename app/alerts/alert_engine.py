SEVERE_WEATHER_CODES = {95, 96, 99}


def evaluate_weather_alerts(weather: dict, city: str, country: str):
    current = weather["current"]
    hourly = weather["hourly"]

    alerts = []

    temperature = current.get("temperature_2m")
    humidity = current.get("relative_humidity_2m")
    wind_speed = current.get("wind_speed_10m")
    weather_code = current.get("weather_code")

    # Rain alert: check the next 3 available hourly slots.
    rain_values = [
        value for value in hourly.get("precipitation_probability", [])[:3]
        if value is not None
    ]

    if rain_values and max(rain_values) >= 60:
        alerts.append({
            "type": "rain",
            "severity": "high" if max(rain_values) >= 80 else "moderate",
            "message": f"Rain probability may reach {max(rain_values)}% in {city}."
        })

    if temperature is not None and temperature >= 40:
        alerts.append({
            "type": "high_temperature",
            "severity": "high",
            "message": f"High temperature alert: {temperature}°C in {city}."
        })

    if temperature is not None and temperature <= 5:
        alerts.append({
            "type": "low_temperature",
            "severity": "moderate",
            "message": f"Low temperature alert: {temperature}°C in {city}."
        })

    if humidity is not None and humidity >= 85:
        alerts.append({
            "type": "high_humidity",
            "severity": "moderate",
            "message": f"High humidity alert: {humidity}% in {city}."
        })

    if wind_speed is not None and wind_speed >= 50:
        alerts.append({
            "type": "high_wind",
            "severity": "high",
            "message": f"High wind alert: {wind_speed} km/h in {city}."
        })

    if weather_code in SEVERE_WEATHER_CODES:
        alerts.append({
            "type": "severe_weather",
            "severity": "critical",
            "message": f"Severe thunderstorm condition detected in {city}."
        })

    return {
        "location": f"{city}, {country}",
        "alert_count": len(alerts),
        "alerts": alerts
    }

def evaluate_personalized_weather_alerts(
    weather: dict,
    city: str,
    country: str,
    preferences: dict,
):
    current = weather["current"]
    hourly = weather["hourly"]

    alerts = []

    temperature = current.get("temperature_2m")
    humidity = current.get("relative_humidity_2m")
    wind_speed = current.get("wind_speed_10m")
    weather_code = current.get("weather_code")

    rain_values = [
        value
        for value in hourly.get("precipitation_probability", [])[:3]
        if value is not None
    ]

    rain_threshold = preferences["rain_probability_threshold"]
    high_temp = preferences["high_temperature_threshold"]
    low_temp = preferences["low_temperature_threshold"]
    humidity_threshold = preferences["humidity_threshold"]
    wind_threshold = preferences["wind_speed_threshold"]

    if (
        preferences["rain_alerts"]
        and rain_values
        and max(rain_values) >= rain_threshold
    ):
        probability = max(rain_values)

        alerts.append({
            "type": "rain",
            "severity": "high" if probability >= 80 else "moderate",
            "message": (
                f"Rain probability may reach {probability}% in {city}."
            )
        })

    if (
        preferences["temperature_alerts"]
        and temperature is not None
        and temperature >= high_temp
    ):
        alerts.append({
            "type": "high_temperature",
            "severity": "high",
            "message": f"High temperature alert: {temperature}°C in {city}."
        })

    if (
        preferences["temperature_alerts"]
        and temperature is not None
        and temperature <= low_temp
    ):
        alerts.append({
            "type": "low_temperature",
            "severity": "moderate",
            "message": f"Low temperature alert: {temperature}°C in {city}."
        })

    if (
        preferences["humidity_alerts"]
        and humidity is not None
        and humidity >= humidity_threshold
    ):
        alerts.append({
            "type": "high_humidity",
            "severity": "moderate",
            "message": f"High humidity alert: {humidity}% in {city}."
        })

    if (
        preferences["wind_alerts"]
        and wind_speed is not None
        and wind_speed >= wind_threshold
    ):
        alerts.append({
            "type": "high_wind",
            "severity": "high",
            "message": f"High wind alert: {wind_speed} km/h in {city}."
        })

    if (
        preferences["severe_weather_alerts"]
        and weather_code in SEVERE_WEATHER_CODES
    ):
        alerts.append({
            "type": "severe_weather",
            "severity": "critical",
            "message": f"Severe thunderstorm condition detected in {city}."
        })

    return {
        "location": f"{city}, {country}",
        "alert_count": len(alerts),
        "alerts": alerts
    }
