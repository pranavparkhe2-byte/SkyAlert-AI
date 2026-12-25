import asyncio

from app.services.location_service import (
    add_location,
    remove_location,
    list_locations
)


async def main():
    print("\n1. ADD LONDON")
    print(await add_location("London", "United Kingdom"))

    print("\n2. DUPLICATE PREVENTION")
    print(await add_location("London", "United Kingdom"))

    print("\n3. LIST LOCATIONS")
    print(list_locations())

    print("\n4. REMOVE LONDON")
    print(remove_location("London", "United Kingdom"))

    print("\n5. LIST AFTER REMOVAL")
    print(list_locations())

    print("\n6. REACTIVATE LONDON")
    print(await add_location("London", "United Kingdom"))

    print("\n7. FINAL LOCATION LIST")
    print(list_locations())


if __name__ == "__main__":
    asyncio.run(main())
