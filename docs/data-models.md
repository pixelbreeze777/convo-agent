# Data Model & State Machine

---

## Pipeline or Flow Overview (Step by Step)

Очередь на один run строится **только из непрочитанных чатов** (DOM: селектор + CSS-состояние unread). Пустой «мусорный» чат без входящего от рекрутера в эту очередь не попадает.

1. **Trigger** — агент стартует (cron или вручную). Session state → `running`.
2. **Scan** — Playwright открывает LinkedIn, собирает список непрочитанных чатов.
3. **Iterate** — агент берёт следующий непрочитанный чат, Chat Pipeline State → `pending` (чат в обработке до исхода `sent` / `skipped` / `failed`).
4. **Parse** — Playwright извлекает сообщения из чата.
5. **Classify** — LLM: это рекрутер? Если **нет** → Conversation State → `ignored` (immutable), исходящего не будет; Chat Pipeline State → `skipped` (обработали, ответ не отправляем). Дальше по этому чату бизнес-логика не ведётся.
6. **Assess stage** — LLM читает Conversation State из БД и текущие сообщения, определяет стадию (`greeted`, `discovery`, …).
7. **Decide outbound** — нужен ли ответ в этом run? Если контекст = **завершение диалога** (например «Thank you», финальное закрытие) и отвечать не нужно → Conversation State → `closed`, Chat Pipeline State → `skipped`. Если ответ нужен — переходим к генерации.
8. **Generate reply** — LLM генерирует ответ по стадии (только если шаг 7 решил отправлять).
9. **Send** — Playwright вставляет текст и отправляет. Chat Pipeline State → `sent`. Conversation State → следующая стадия (если применимо).
10. **Next chat** — следующий непрочитанный чат, с шага 3.
11. **Complete** — непрочитанных не осталось. Session State → `completed`. Дайджест в Telegram.

---

## State Machine Diagrams

### Session State

```
[cron/manual]
      ↓
  RUNNING ──────────────→ FAILED
      │
      ↓
  COMPLETED
```

### Chat Pipeline State

`pending` объединяет «взяли в работу» и весь разбор до финала (parse → classify → …); отдельный state под миллисекундный переход не нужен.

```
  PENDING ──────────────→ SKIPPED
     │
     ├─→ FAILED ──→ (manual retry) ──→ PENDING
     │
     │ stuck >5min ──→ PENDING
     │
     ↓
   SENT  ✓
```

### Conversation State (Business)

```
   NEW ──────────────────────→ IGNORED  ✗ (immutable)
    │
    ↓
 GREETED
    │
    ↓
DISCOVERY ──→ DISCOVERY (loop)
    │
    ↓
INVITE_SENT
    │
    ↓
 CLOSED  ✓ (immutable)
```

---

## 1. Session State (Pipeline Orchestration - one run)

Описывает состояние одного запуска агента целиком.

### States


| State       | Description                              |
| ----------- | ---------------------------------------- |
| `running`   | Session started, processing chats        |
| `completed` | No more unread chats, session finished   |
| `failed`    | Session crashed with unhandled exception |


### Transitions


| From      | To          | Trigger                         |
| --------- | ----------- | ------------------------------- |
| `running` | `completed` | No more unread chats to process |
| `running` | `failed`    | Unhandled exception in session  |


### Alerts


| Event             | Notification                                          |
| ----------------- | ----------------------------------------------------- |
| Session completed | ✅ Session done: N chats checked/ M failed / K skipped |
| Session failed    | ❌ Session crashed + error message                     |


---

## 2. Chat Pipeline State (Technical — per chat)

Технический статус **одного прохода** по чату в рамках run. Очередь — только **unread**; если чат взят в работу, у него уже есть входящие от контрагента (иначе он не попал бы в выборку по правилам UI).

Состояния **`pending` и бывший `sending` объединены в `pending`**: от момента выбора чата до завершения шагов (парсинг, классификация, решение об ответе, генерация при необходимости). Подшаги при желании логируются отдельно (поля/timestamp), без второго значения enum.

### Семантика `skipped`

`skipped` — чат **обработан**, **исходящего сообщения не было** по осознанному решению, не из-за «не дошли очередь»:

- не рекрутер → вместе с Conversation `ignored`;
- рекрутер написал, но **отвечать не нужно** (например «Thank you», вежливое закрытие, шум) → часто в паре с Conversation **`closed`**, если по контексту это **завершение диалога**.

Это не состояние «ждём рекрутера вместо ответа» — ожидание следующего сообщения отражается в **Conversation** (`greeted`, `discovery`, …), а не в pipeline `skipped`.

### States


| State     | Description                                                                                        |
| --------- | -------------------------------------------------------------------------------------------------- |
| `pending` | Чат **в обработке** в этом run: парсинг, классификация, решение об ответе, генерация (если нужна), до исхода в `sent` / `skipped` / `failed` |
| `sent`    | Исходящее сообщение отправлено успешно (в автоматизации: успешное завершение действия Send в UI)    |
| `skipped` | Обработка завершена **без** исходящего: `ignored`, или «не рекрутер» / «ответ не нужен» / закрытие |
| `failed`  | Ошибка с перехватом исключения                                                                     |


### Transitions


| From      | To        | Trigger                                                                 |
| --------- | --------- | ----------------------------------------------------------------------- |
| *(вход)*  | `pending` | Чат выбран из очереди непрочитанных для прохода в этом run               |
| `pending` | `sent`    | Отправка выполнена                                                      |
| `pending` | `skipped` | Не рекрутер → `ignored`; или ответ не нужен / диалог закрыт → часто `closed` |
| `pending` | `failed`  | Исключение                                                              |
| `failed`  | `pending` | Ручной retry (например из Telegram)                                     |

Если чат **слишком долго** остаётся в `pending` (зависание UI, баг), срабатывает политика **stuck timeout**: сброс таймеров / повтор постановки в очередь / алерт — без отдельного enum-состояния.

### Forbidden

- `sent` → anything (immutable)
- `skipped` → anything внутри того же run (на следующий run для этого чата pipeline снова от слоя очереди / сессии)
- `failed` → `sent` / `skipped` (сначала сброс в `pending` при retry)


### Alerts


| Event               | Notification                                    |
| ------------------- | ----------------------------------------------- |
| Stuck timeout reset | ⚠️ Chat {id} stuck in pending, reset по политике |
| Exception caught  | ❌ Chat {id} failed + error message              |


---

## 3. Conversation State (Business — per chat)

Описывает этап разговора с рекрутером. Обновляется после решений агента (в т.ч. после отправки или после решения «закрыть без отправки»).

### Stages


| Stage         | Description                                                 |
| ------------- | ----------------------------------------------------------- |
| `ignored`     | Не рекрутер — не обрабатываем дальше (immutable)            |
| `new`         | Первое сообщение, ещё не отвечали                         |
| `greeted`     | Ответили с интересом, ждём деталей                          |
| `discovery`   | Обмен деталями (сроки, зарплата, локация, стек)             |
| `invite_sent` | Слот / ссылка отправлены, ждём бронь                        |
| `closed`      | Конец жизненного цикла: подтверждён звонок **или** по контексту диалог завершён (в т.ч. «thank you» / закрытие без дальнейших шагов) |


### Transitions


| From          | To            | Trigger |
| ------------- | ------------- | ------- |
| `new`         | `ignored`     | Классификатор: не рекрутер |
| `new`         | `greeted`     | Агент отправил приветствие + интерес |
| `greeted`     | `discovery`   | Рекрутер ответил вопросами / деталями |
| `discovery`   | `discovery`   | Ещё вопросы от рекрутера |
| `discovery`   | `invite_sent` | Вопросов больше нет — агент отправил расписание / ссылку |
| `invite_sent` | `closed`      | Рекрутер подтвердил звонок / бронь |
| *любая*       | `closed`      | По контексту сообщения — **завершение диалога** (в т.ч. финальное «спасибо» без необходимости ответа); pipeline при этом → `skipped` |

### Forbidden

- `ignored` → anything (immutable)
- `closed` → anything (immutable) в рамках **той же** бизнес-логики; см. ниже про новое сообщение
- `invite_sent` → `discovery` (без отката назад)

### Новое сообщение после `closed`

Если рекрутер снова пишет после `closed`, политика на стороне продукта: например новый цикл (`new` / отдельная стадия «reopened») или ручная обработка. Это фиксируется отдельным правилом, не ломая immutability записи о прошлом закрытии без миграции истории.

### Alerts


| Event             | Notification |
| ----------------- | ------------ |
| `ignored` set     | ℹ️ Chat {id} ignored — not a recruiter |
| `invite_sent` set | 🎯 Chat {id} — schedule sent |
| `closed` set      | 🏆 Chat {id} — dialogue completed (call booked **or** contextual closure) |

