import asyncio
from pprint import pprint

from app.services.monitoring_service import run_weather_monitoring


async def main():
    print("\nStarting SkyAlert AI Weather Monitoring...\n")

    result = await run_weather_monitoring()

    print("MONITORING RESULT:")
    pprint(result)


if __name__ == "__main__":
    asyncio.run(main())
