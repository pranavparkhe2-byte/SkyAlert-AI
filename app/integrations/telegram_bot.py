import os
import asyncio
import httpx

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import TelegramUser

from app.services.command_service import parse_command
from app.services.geocoding_service import search_location
from app.services.weather_service import get_weather
from app.services.weather_formatter import format_weather, format_forecast
from app.services.comparison_service import format_comparison
from app.services.telegram_link_service import consume_link_token


load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN missing from .env")

BASE_URL = f"https://api.telegram.org/bot{TOKEN}"


async def send_message(client, chat_id, message):
    response = await client.post(
        f"{BASE_URL}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": message
        }
    )
    response.raise_for_status()


def save_telegram_user(user_data, chat_id):
    with Session(engine) as session:
        telegram_id = user_data["id"]

        existing_user = session.scalar(
            select(TelegramUser).where(
                TelegramUser.telegram_id == telegram_id
            )
        )

        if existing_user:
            existing_user.chat_id = chat_id
            existing_user.username = user_data.get("username")
            existing_user.first_name = user_data.get("first_name")
            existing_user.last_name = user_data.get("last_name")
            existing_user.is_active = True

            session.commit()
            return "updated"

        new_user = TelegramUser(
            telegram_id=telegram_id,
            chat_id=chat_id,
            username=user_data.get("username"),
            first_name=user_data.get("first_name"),
            last_name=user_data.get("last_name"),
            is_active=True
        )

        session.add(new_user)
        session.commit()
        return "registered"


async def resolve_location(location_text):
    parts = [part.strip() for part in location_text.split(",")]
    city_name = parts[0]
    qualifier = " ".join(parts[1:]).casefold()

    if not city_name:
        return {
            "status": "not_found"
        }

    places = await search_location(city_name)

    matches = [
        place for place in places
        if place.get("name")
        and place["name"].casefold() == city_name.casefold()
    ]

    if qualifier:
        qualifier_parts = [
            part.casefold()
            for part in parts[1:]
            if part
        ]

        matches = [
            place for place in matches
            if all(
                part in " ".join([
                    place.get("country") or "",
                    place.get("state") or ""
                ]).casefold()
                for part in qualifier_parts
            )
        ]
    if not matches:
        return {
            "status": "not_found"
        }

    if len(matches) > 1:
        options = []
        for place in matches:
            details = [
                place.get("state"),
                place.get("country")
            ]
            details = [item for item in details if item]
            options.append(
                f"• {place['name']}, {', '.join(details)}"
            )

        return {
            "status": "multiple",
            "message": (
                "I found multiple locations. Please specify the "
                "country or state:\n\n" + "\n".join(options)
            )
        }

    return {
        "status": "success",
        "location": matches[0]
    }


async def fetch_location_weather(location_text):
    result = await resolve_location(location_text)

    if result["status"] != "success":
        return result

    place = result["location"]

    weather = await get_weather(
        place["latitude"],
        place["longitude"],
        place["timezone"]
    )

    return {
        "status": "success",
        "location": place,
        "weather": weather
    }


def get_help_message():
    return (
        "🌦️ SkyAlert AI — Available Commands\n\n"
        "/start - Register or reconnect your account\n"
        "/link CODE - Link your website account\n"

        "/help - Show available commands\n\n"
        "/weather Pune - Current weather\n"
        "/forecast Pune - Next 24 hours forecast\n"
        "/compare Pune and London - Compare two cities\n\n"
        "You can specify a country when needed:\n"
        "/weather Pune, India"
    )


async def handle_command(client, chat_id, message_text):
    command_text = message_text.strip()

    if command_text.startswith("/"):
        command_text = command_text[1:]

    words = command_text.split(maxsplit=1)

    if words:
        words[0] = words[0].split("@")[0]
        command_text = " ".join(words)

    parsed = parse_command(command_text)
    command = parsed.get("command")

    if command == "help":
        await send_message(client, chat_id, get_help_message())
        return

    if command in ("weather", "forecast"):
        result = await fetch_location_weather(parsed["location"])

        if result["status"] == "multiple":
            await send_message(client, chat_id, result["message"])
            return

        if result["status"] != "success":
            await send_message(
                client,
                chat_id,
                "Location not found. Please check the city name and try again."
            )
            return

        place = result["location"]
        weather = result["weather"]

        if command == "weather":
            reply = format_weather(
                place["name"],
                place["country"],
                weather
            )
        else:
            reply = format_forecast(
                place["name"],
                place["country"],
                weather
            )

        await send_message(client, chat_id, reply)
        return

    if command == "compare":
        first_result = await fetch_location_weather(
            parsed["location1"]
        )

        if first_result["status"] != "success":
            reply = first_result.get(
                "message",
                f"Could not identify the first location: {parsed['location1']}"
            )
            await send_message(client, chat_id, reply)
            return

        second_result = await fetch_location_weather(
            parsed["location2"]
        )

        if second_result["status"] != "success":
            reply = second_result.get(
                "message",
                f"Could not identify the second location: {parsed['location2']}"
            )
            await send_message(client, chat_id, reply)
            return

        place1 = first_result["location"]
        place2 = second_result["location"]

        reply = format_comparison(
            place1["name"],
            place1["country"],
            first_result["weather"],
            place2["name"],
            place2["country"],
            second_result["weather"]
        )

        await send_message(client, chat_id, reply)
        return

    await send_message(
        client,
        chat_id,
        "Unknown command. Type /help to see available commands."
    )


async def main():
    offset = None

    print("[SkyAlert AI] Telegram bot is running...")

    async with httpx.AsyncClient(timeout=35.0) as client:
        while True:
            try:
                response = await client.get(
                    f"{BASE_URL}/getUpdates",
                    params={
                        "offset": offset,
                        "timeout": 25
                    }
                )
                response.raise_for_status()

                updates = response.json().get("result", [])

                for update in updates:
                    offset = update["update_id"] + 1

                    message = update.get("message", {})
                    chat = message.get("chat", {})
                    user_data = message.get("from", {})
                    message_text = message.get("text", "").strip()

                    if not chat or not message_text:
                        continue

                    chat_id = chat["id"]
                    first_word = message_text.split()[0]
                    command = first_word.split("@")[0].lower()

                    try:
                        if command == "/start":
                            if user_data:
                                status = save_telegram_user(
                                    user_data,
                                    chat_id
                                )
                                print(
                                    f"[SkyAlert AI] Telegram user {status}."
                                )

                            await send_message(
                                client,
                                chat_id,
                                "Welcome to SkyAlert AI! 🌦️\n\n"
                                "Your Telegram account is now registered.\n"
                                "Type /help to explore weather commands."
                            )


                        elif command == "/link":
                            parts = message_text.split(maxsplit=1)

                            if chat.get("type") != "private":
                                reply = "Account linking is available only in a private chat."
                            elif len(parts) != 2 or not parts[1].strip():
                                reply = "Usage: /link YOUR_CODE"
                            else:
                                result = consume_link_token(
                                    parts[1].strip(),
                                    user_data,
                                    chat_id
                                )
                                messages = {
                                    "success": "? Your Telegram account is successfully linked to SkyAlert AI!",
                                    "invalid": "? Invalid linking code. Generate a new code.",
                                    "expired": "? This linking code has expired. Generate a new code.",
                                    "already_used": "?? This linking code has already been used.",
                                    "telegram_already_linked": "?? This Telegram account is already linked to another website account.",
                                    "website_account_already_linked": "?? This website account already has a linked Telegram account."
                                }
                                reply = messages.get(
                                    result["status"],
                                    "Unable to link your account. Please try again."
                                )

                            await send_message(client, chat_id, reply)

                        else:
                            await handle_command(
                                client,
                                chat_id,
                                message_text
                            )

                    except Exception as error:
                        print(
                            f"[SkyAlert AI] Command error: {error}"
                        )
                        await send_message(
                            client,
                            chat_id,
                            "Something went wrong while processing "
                            "your request. Please try again."
                        )

            except httpx.HTTPError as error:
                print(f"[SkyAlert AI] Telegram API error: {type(error).__name__}: {error!r}")
                await asyncio.sleep(5)

            except Exception as error:
                print(f"[SkyAlert AI] Application error: {error}")
                await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())


