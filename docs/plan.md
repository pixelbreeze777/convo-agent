# Plan: Layered Architecture Foundation

## Goal

Создать минимальный, понятный и расширяемый каркас Layered архитектуры для агента.

## Context

- Приложение строится как набор слоёв с чёткими зонами ответственности.
- Ключевая идея: Separation of Concerns — не размазывать логически похожий функционал по разным компонентам.
- На этом этапе делаем только каркас (без реализации бизнес-логики).

## Implementation Steps

### Phase 1 — Создание структуры системы

- Создать Layered архитектуру в проекте (`Session Layer`, `Playwright Layer`, `Linkedin Layer`, `DB Layer`, `Telegram Layer`) c упором на Separation of Concerns.
- Зафиксировать структуру на пакетах: `session`, `playwright_layer`, `linkedin`, `db`, `telegram`.
- Создать пустой костяк классов и методов в каждом пакете каждого Layer-а; методы должны соответствовать step-ам pipeline.

### Phase 2 — Placeholder

- TBD

### Phase 3 — Placeholder

- TBD

## Decisions Made

- TBD

## Open Questions

- TBD

