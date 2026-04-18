# LinkedIn Automation Agent

## Project Overview
Playwright + Python tool to automate some Linkedin actions and routines.
DM messages classified with LLM(Claude), providing suitable reply.
Logs to DB(SQLite) for working with Data in advance
User interface to the tool using Telegram Bot commands
Reports and stats via Telegram Bot

## Stack
- Python 3.12.3, Playwright (sync API)
- SQLite via `sqlite3` stdlib
- Claude API (claude-sonnet-4) for classification + reply generation
- python-telegram-bot for Telegram interface

## Architecture
@docs/architecture.md

## Current Plan
@docs/plan.md

## Data models and States
@docs/data-models.md

## Commands
- `python main start.py` - запустить Telegram бота вручную
- `pytest tests/ -x` — запустить тесты
- `alembic upgrade head` — применить миграции

## Rules
- Playwright сессия сохраняется в 'data/'
- Логи пишем структурированно через `structlog`, не `print`
- Use "reST" formatting 
- Don't create a lot of useless documentation in @docs. Create it only when I ask

## Do NOT touch
- `db/migrations/` — только через alembic
- `data/` - только для хранения Playwright сессий




