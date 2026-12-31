# Annoytify

A personal weekly planner with title-based workload estimates and adaptive Telegram reminders. Create, move, complete, or delete tasks from the web planner.

## Run locally

You'll need Python 3.10 or newer, uv, and Docker Desktop with Compose. From the project folder, create a local .env file and set POSTGRES_PASSWORD to a password of your choice. Keep that file private.

~~~powershell
uv sync --locked
docker compose up -d db
docker compose exec -T db pg_isready -h 127.0.0.1 -U annoytify -d annoytify
~~~

Once PostgreSQL reports that it is accepting connections, apply the migrations and start FastAPI.

~~~powershell
uv run --locked --env-file .env python -m alembic upgrade head
uv run --locked --env-file .env python -m uvicorn app:app
~~~

Open the [weekly planner](http://127.0.0.1:8000/planner) or the [API docs](http://127.0.0.1:8000/docs).

## Telegram reminders

For live delivery, create a bot with BotFather, start a private chat with it, and add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env. Keep Docker Desktop and PostgreSQL running.

Preview reminders in a separate terminal:

~~~powershell
uv run --locked --env-file .env python -m reminder_worker --timezone Asia/Kolkata --once
~~~

To check continuously, omit --once. Add --send to enable Telegram delivery. Default quiet hours are 11 p.m. to 7 a.m. in the selected timezone.

On Windows, start-reminder-worker.cmd defaults to dry run and accepts --send for live delivery. Set its UV_EXE value to your own uv.exe path before using it on another PC. You can launch it at sign-in with Windows Task Scheduler. The default log path is %LOCALAPPDATA%\Annoytify\reminder-worker.log.
