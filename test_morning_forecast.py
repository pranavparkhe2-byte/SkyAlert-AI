import asyncio

from app.services.morning_forecast_service import run_morning_forecasts


async def main():
    print("Morning Forecast Test Started.")

    result = await run_morning_forecasts(
        force=True,
        dry_run=True
    )

    print("\nMORNING FORECAST TEST RESULT")
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
