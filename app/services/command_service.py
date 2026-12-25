import re


def parse_command(message: str):
    text = message.strip()

    if not text:
        return {"command": "invalid", "message": "Empty command"}

    if text.casefold() == "help":
        return {"command": "help"}

    patterns = [
        (r"^weather\s+(.+)$", "weather"),
        (r"^forecast\s+(.+)$", "forecast"),
        (r"^rain\s+alert\s+(.+)$", "rain_alert")
    ]

    for pattern, command in patterns:
        match = re.match(pattern, text, re.IGNORECASE)
        if match:
            return {
                "command": command,
                "location": match.group(1).strip()
            }

    match = re.match(
        r"^compare\s+(.+?)\s+and\s+(.+)$",
        text,
        re.IGNORECASE
    )

    if match:
        return {
            "command": "compare",
            "location1": match.group(1).strip(),
            "location2": match.group(2).strip()
        }

    return {
        "command": "invalid",
        "message": "Unknown command. Type Help to see available commands."
    }
