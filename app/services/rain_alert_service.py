from datetime import datetime

def format_rain_alert(city: str, country: str, weather: dict):
    hourly = weather["hourly"]
    current_time = datetime.fromisoformat(weather["current"]["time"])

    forecast = []

    for i, timestamp in enumerate(hourly["time"]):
        forecast_time = datetime.fromisoformat(timestamp)

        if forecast_time < current_time:
            continue

        rain_probability = hourly["precipitation_probability"][i]
        precipitation = hourly["precipitation"][i]
        weather_code = hourly["weather_code"][i]

        if rain_probability is not None and rain_probability >= 30:
            forecast.append({
                "time": forecast_time,
                "probability": rain_probability,
                "precipitation": precipitation,
                "code": weather_code
            })

        if len(forecast) == 24:
            break

    if not forecast:
        return (
            f"🌤️ SkyAlert AI — Rain Alert\n"
            f"📍 {city}, {country}\n\n"
            "No significant rain probability detected "
            "in the available upcoming hourly forecast."
        )

    maximum = max(item["probability"] for item in forecast)

    if maximum >= 80:
        risk = "🔴 High Rain Risk"
    elif maximum >= 50:
        risk = "🟠 Moderate Rain Risk"
    else:
        risk = "🟡 Low Rain Risk"

    first_rain = forecast[0]
    last_rain = forecast[-1]

    lines = [
        "🌧️ SkyAlert AI — Rain Alert",
        f"📍 {city}, {country}",
        "",
        risk,
        f"Maximum Rain Probability: {maximum}%",
        "",
        "EXPECTED RAIN PERIOD",
        f"From: {first_rain['time'].strftime('%d %b, %I:%M %p')}",
        f"Until: {last_rain['time'].strftime('%d %b, %I:%M %p')}",
        "",
        "HOURLY RAIN DETAILS"
    ]

    for item in forecast:
        lines.append(
            f"{item['time'].strftime('%I:%M %p')} | "
            f"Rain: {item['probability']}% | "
            f"Precipitation: {item['precipitation']} mm"
        )

    return "\n".join(lines)
