# SkyAlert AI

### Global Weather Intelligence Platform

**From Weather Forecasting to Autonomous Weather Intelligence**

SkyAlert AI is a weather intelligence platform designed to monitor weather conditions, analyze weather information, and deliver personalized weather alerts through Telegram.

The long-term vision is to evolve beyond conventional weather applications into an intelligent platform that helps individuals, businesses, and communities understand weather conditions and make informed decisions.

## Project Vision

**Understand. Predict. Analyze. Decide. Act.**

SkyAlert AI aims to combine global weather data, predictive intelligence, local AI, knowledge retrieval, and agentic workflows into one integrated platform.


## Current Features

- Global location search and weather lookup.
- Weather information powered by Open-Meteo.
- User registration and authentication.
- JWT-based authentication.
- Argon2 password hashing.
- Personal location management.
- User-specific notification preferences.
- Telegram account linking.
- Telegram weather commands.
- Personalized weather monitoring.
- Rain and weather alerts.
- Duplicate notification prevention.
- Telegram notification delivery with retry handling.
- Scheduled weather monitoring.
- Morning forecast generation and logging.
- Admin notification monitoring.
- PostgreSQL-backed data persistence.


## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Database Driver | Psycopg |
| Authentication | JWT, PyJWT |
| Password Hashing | Argon2, pwdlib |
| Weather Provider | Open-Meteo |
| Notifications | Telegram Bot API |
| Scheduler | APScheduler |
| Testing | Pytest, Pytest-Asyncio |
| Version Control | Git, GitHub |


## Architecture

```text
                    SkyAlert AI
                         |
                   FastAPI Backend
                         |
              +----------+----------+
              |          |          |
           Auth API  Weather API  Admin API
              |          |          |
              +----------+----------+
                         |
                    Service Layer
                         |
          +--------------+--------------+
          |              |              |
       Weather       Monitoring      Telegram
       Services       Services       Services
          |              |              |
          +--------------+--------------+
                         |
                  PostgreSQL Database
                         |
                     APScheduler
```

## Project Structure

```text
app/
|-- api/          # REST API endpoints
|-- auth/         # Authentication and authorization
|-- database/     # Database models and connection
|-- services/     # Weather, monitoring and notification services
|-- scheduler/    # Scheduled background jobs
|-- workers/      # Notification retry worker and runner
|-- integrations/ # Telegram integration
alembic/          # Database migrations
test_*.py         # Automated test files
```

## Installation & Setup

### Prerequisites
- Python 3.12 or newer
- PostgreSQL
- Git
- Telegram account

### 1. Clone the repository

```powershell
git clone YOUR_REPOSITORY_URL
cd SkyAlert-AI
```

### 2. Create virtual environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies
```powershell
pip install -r requirements.txt
```

### 4. Configure environment variables
Copy the example environment file:
```powershell
Copy-Item .env.example .env
```
Update the database credentials, JWT secret and Telegram bot token in your local .env file.

### 5. Start the backend
```powershell
uvicorn app.main:app --reload
```

API documentation: http://127.0.0.1:8000/docs

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | / | Application status |
| GET | /health | Health check |
| GET | /weather | Weather lookup |
| POST | /auth/register | User registration |
| POST | /auth/login | User login |
| GET | /auth/me | Current user profile |
| POST | /command | Weather commands |
| POST | /locations | Add location |
| GET | /locations | List user locations |
| DELETE | /locations/{city} | Delete location |
| GET | /preferences | Get notification preferences |
| PATCH | /preferences | Update notification preferences |
| POST | /telegram/link-token | Generate Telegram linking token |
| GET | /admin/notifications/summary | Admin notification summary |
| GET | /admin/notifications/failures | Admin failure history |

## Telegram Bot Commands

| Command | Description |
|---|---|
| /start | Start the SkyAlert AI bot |
| /help | View available commands |
| /weather | Get current weather information |
| /forecast | Get weather forecast information |
| /compare | Compare weather between locations |

## Testing

Install development dependencies:
```powershell
pip install -r requirements-dev.txt
```

Run the verified automated regression suite using the project test files.

**Latest verified result:** 156 tests passed.

## Roadmap
- [x] Core FastAPI backend
- [x] User authentication and authorization
- [x] Telegram integration
- [x] Notification reliability and retry handling
- [ ] Morning forecast Telegram delivery
- [ ] Next.js frontend and dashboard
- [ ] Local AI and RAG integration
- [ ] Agentic weather intelligence
- [ ] ML-based weather anomaly detection
- [ ] Global weather intelligence expansion
- [x] Personalized weather monitoring

## Security
- Never commit .env files or API credentials.
- Use strong JWT secrets.
- Keep the Telegram bot token private.
- Protect admin endpoints with authorization.
- External weather data does not replace official emergency warnings.

## License
No open-source license has been selected yet. All rights reserved unless a license is added.

## Project Status
SkyAlert AI is under active development. Features and architecture may evolve as the platform expands.




## Background Processes

Run these processes in separate terminals from the project root.

### Scheduler
```powershell
python -m app.scheduler.scheduler_runner
```

### Notification Retry Worker
```powershell
python -m app.workers.notification_worker_runner
```

Note: The notification worker can send real Telegram messages.
