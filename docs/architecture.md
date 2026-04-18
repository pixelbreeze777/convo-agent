# Convo Automation Agent - Architecture

## Overview

Automation agent для обработки входящих сообщений LinkedIn от рекрутеров:  
читает диалоги -> классифицирует -> отвечает/скипает -> логирует -> репортит в Telegram.

Запускается по расписанию (CRON) или вручную через Telegram-бота.

---

## Layers

```
┌─────────────────────────────────────────────────┐
│                  Telegram Layer                  │
├─────────────────────────────────────────────────┤
│                  Session Layer                   │
├─────────────────────────────────────────────────┤
│              LinkedIn Layer (Business)           │
├──────────────────────┬──────────────────────────┤
│      LLM Layer       │    Playwright Layer       │
├──────────────────────┴──────────────────────────┤
│                   Data Layer                     │
└─────────────────────────────────────────────────┘
```

---

## Telegram Layer

`bot/`

- Приём команд (`/start`, `/status`, `/starred`, `/sessions`)
- Отправка дайджеста после каждой сессии
- Ручной запуск сессии

---

## Session Layer

`session/`

- Оркестрация pipeline:  enter Playwright session -> check chats/another action -> classify a chat/ state -> respond -> log
- Обработка ошибок верхнего уровня
- Не содержит бизнес-логики

---

## LinkedIn Layer

`linkedin/`

- Бизнес-логика обработки диалогов
- Бизнес обертка для Playwright Layer. Методы: открыть чаты, проверить последний непрочитанынй чат, прочитать сообщения в чате, написать сообщение
- Правила: какие диалоги обрабатывать, когда пропускать, когда ставить starred

---

## LLM Layer

`llm/`

- Классификация диалога: `label`, `confidence`, `reasoning`
- Генерация текста ответа
- Версионирование промптов: `prompts/{module}/v{N}.txt`

Категории: `recruiter_spam` / `relevant_offer` / `follow_up` / `reply_needed` / `other`

---

## Playwright Layer

`playwright_driver/`

- Управление браузером, cookies persistence
- Чтение диалогов и сообщений
- Отправка сообщений

> ⚠️ Single Point of Failure — любое изменение UI LinkedIn ломает этот слой.

---

## Data Layer

`db/`

- SQLite
- Хранение диалогов, пользователей, результатов классификации, истории сессий
- Миграции через Alembic

---

## Session Pipeline

```
CRON / Telegram
       │
       ▼
  Session Layer
       │
       ├─► Playwright: create/get/save Playwright session, check unread chats, scrape chat messages, star a chat for manual check 
       ├─► LLM: classify a chat and state of a chat
       ├─► LinkedIn: decide (reply / skip / starred)
       ├─► DB: update 
       ├─► LLM: generate response
       ├─► Playwright: send
       ├─► DB: write 
       └─► Telegram: digest
```

---

## Project Structure

```
linkedin-agent/
├── session/
├── playwright_driver/
├── data/
├── linkedin/
├── llm/
│   └── prompts/
├── db/
│   └── migrations/
├── telegram/
├── tests/
├── config.yaml
├── CLAUDE.md
└── .env
```

