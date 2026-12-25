from app.services.weather_formatter import WEATHER_CODES


def format_comparison(city1: str, country1: str, weather1: dict,
                      city2: str, country2: str, weather2: dict):

    current1 = weather1["current"]
    current2 = weather2["current"]

    daily1 = weather1["daily"]
    daily2 = weather2["daily"]

    condition1 = WEATHER_CODES.get(current1["weather_code"], "Unknown")
    condition2 = WEATHER_CODES.get(current2["weather_code"], "Unknown")

    rows = [
        ("Temperature", current1["temperature_2m"], current2["temperature_2m"], "°C"),
        ("Feels Like", current1["apparent_temperature"], current2["apparent_temperature"], "°C"),
        ("Humidity", current1["relative_humidity_2m"], current2["relative_humidity_2m"], "%"),
        ("Wind", current1["wind_speed_10m"], current2["wind_speed_10m"], "km/h"),
        ("Maximum", daily1["temperature_2m_max"][0], daily2["temperature_2m_max"][0], "°C"),
        ("Minimum", daily1["temperature_2m_min"][0], daily2["temperature_2m_min"][0], "°C"),
        ("Rain Probability", daily1["precipitation_probability_max"][0], daily2["precipitation_probability_max"][0], "%")
    ]

    lines = [
        "🌍 SkyAlert AI — Weather Comparison",
        "",
        f"📍 {city1}, {country1}  VS  {city2}, {country2}",
        "",
        f"{'METRIC':<20} | {city1} | {city2}",
        "-" * 55
    ]

    for label, value1, value2, unit in rows:
        lines.append(
            f"{label:<20} | {value1} {unit} | {value2} {unit}"
        )

    lines.extend([
        "",
        "WEATHER CONDITIONS",
        f"{city1}: {condition1}",
        f"{city2}: {condition2}"
    ])

    return "\n".join(lines)
