from datetime import datetime

WEATHER_CODES = {
    0: "Clear Sky",
    1: "Mainly Clear",
    2: "Partly Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime Fog",
    51: "Light Drizzle",
    53: "Moderate Drizzle",
    55: "Dense Drizzle",
    61: "Slight Rain",
    63: "Moderate Rain",
    65: "Heavy Rain",
    71: "Slight Snow",
    73: "Moderate Snow",
    75: "Heavy Snow",
    80: "Rain Showers",
    81: "Moderate Rain Showers",
    82: "Heavy Rain Showers",
    95: "Thunderstorm",
    96: "Thunderstorm with Hail",
    99: "Severe Thunderstorm"
}


def format_weather(city: str, country: str, weather: dict):
    current = weather["current"]
    daily = weather["daily"]

    condition = WEATHER_CODES.get(current["weather_code"], "Unknown")
    date = datetime.fromisoformat(current["time"]).strftime("%d %B %Y")
    sunrise = datetime.fromisoformat(daily["sunrise"][0]).strftime("%I:%M %p")
    sunset = datetime.fromisoformat(daily["sunset"][0]).strftime("%I:%M %p")

    return f"""🌤️ SkyAlert AI — {city}, {country}

📅 {date}

CURRENT WEATHER
🌡️ Temperature: {current['temperature_2m']}°C
🤔 Feels Like: {current['apparent_temperature']}°C
💧 Humidity: {current['relative_humidity_2m']}%
🌬️ Wind: {current['wind_speed_10m']} km/h
☁️ Condition: {condition}

TODAY'S FORECAST
🔺 Maximum: {daily['temperature_2m_max'][0]}°C
🔻 Minimum: {daily['temperature_2m_min'][0]}°C
🌧️ Rain Probability: {daily['precipitation_probability_max'][0]}%

🌅 Sunrise: {sunrise}
🌇 Sunset: {sunset}"""


def format_forecast(city: str, country: str, weather: dict):
    hourly = weather["hourly"]
    current_time = datetime.fromisoformat(weather["current"]["time"])

    forecast_times = [
        (i, datetime.fromisoformat(timestamp))
        for i, timestamp in enumerate(hourly["time"])
        if datetime.fromisoformat(timestamp) >= current_time
    ][:24]

    lines = [
        "🌤️ SkyAlert AI — Next 24 Hours",
        f"📍 {city}, {country}",
        f"🕒 Updated: {current_time.strftime('%d %b, %I:%M %p')}",
        "",
        "HOURLY FORECAST"
    ]

    for i, timestamp in forecast_times:
        time_label = timestamp.strftime("%I:%M %p")
        temperature = hourly["temperature_2m"][i]
        rain = hourly["precipitation_probability"][i]
        humidity = hourly["relative_humidity_2m"][i]
        wind = hourly["wind_speed_10m"][i]
        code = hourly["weather_code"][i]
        condition = WEATHER_CODES.get(code, "Unknown")

        lines.append(
            f"{time_label} | {temperature}°C | {condition} | "
            f"Rain: {rain}% | Humidity: {humidity}% | Wind: {wind} km/h"
        )

    return "\n".join(lines)
