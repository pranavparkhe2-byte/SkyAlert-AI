from app.services.command_service import parse_command

test_commands = [
    "Weather Pune",
    "Forecast London",
    "Rain alert Delhi",
    "Compare Pune and Mumbai",
    "Compare New Delhi, London",
    "Help",
    "Hello",
    ""
]

for command in test_commands:
    print(f"\nInput: {command}")
    print("Output:", parse_command(command))
