"""
LinkedIn Connector: вход в LinkedIn через Playwright (async API) и подсчёт приглашений в сеть.
Сессия сохраняется в user_data_dir — при первом запуске нужно войти вручную.
Задержки случайные (1–3 сек), чтобы поведение выглядело естественно и снизить риск ограничений со стороны LinkedIn.
"""
import asyncio
import random
import re
import uuid
from pathlib import Path
from typing import Optional

from playwright.async_api import async_playwright, BrowserContext, Page

from src.logging_config import get_logger

log = get_logger("linkedin")

# Диапазон пауз между действиями (секунды), имитация человека
DELAY_MIN_SEC = 1.0
DELAY_MAX_SEC = 3.0
# Пауза между нажатиями Accept (3–10 секунд по рекомендациям безопасности)
DELAY_BETWEEN_ACCEPTS_MIN_SEC = 3
DELAY_BETWEEN_ACCEPTS_MAX_SEC = 10


def _random_delay() -> float:
    """Случайная пауза в секундах в диапазоне [DELAY_MIN_SEC, DELAY_MAX_SEC]."""
    return random.uniform(DELAY_MIN_SEC, DELAY_MAX_SEC)


def _random_delay_between_accepts() -> float:
    """Случайная пауза между нажатиями Accept (1–3 мин)."""
    return random.uniform(DELAY_BETWEEN_ACCEPTS_MIN_SEC, DELAY_BETWEEN_ACCEPTS_MAX_SEC)


def _is_linkedin_canned_reply(text: str) -> bool:
    """Текст вида «Reply to conversation with "…"» — заготовленная кнопка LinkedIn, не сообщение."""
    if not text or len(text) < 20:
        return False
    t = text.strip()
    return t.startswith("Reply to conversation with ") or t.startswith("Reply to conversation with \"")


class LinkedInConnector:
    def __init__(self, user_data_dir: str, headless: bool = False):
        self.user_data_dir = Path(user_data_dir)
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        self.headless = headless
        self._playwright = None
        self._context: Optional[BrowserContext] = None

    async def _launch(self) -> BrowserContext:
        if self._context is not None:
            return self._context
        log.info("browser launch user_data_dir=%s headless=%s", self.user_data_dir, self.headless)
        self._playwright = await async_playwright().start()
        self._context = await self._playwright.chromium.launch_persistent_context(
            str(self.user_data_dir),
            headless=self.headless,
            channel="chromium",
            args=["--disable-blink-features=AutomationControlled"],
            viewport={"width": 1280, "height": 720},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        return self._context

    async def close(self) -> None:
        if self._context:
            log.debug("browser close")
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None
        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    def is_logged_in(self, page: Page) -> bool:
        """Проверяет, что мы не на странице логина."""
        url = page.url
        return "login" not in url.lower() and "auth" not in url.lower()

    async def get_invitations_count(self) -> int:
        """Только подсчёт приглашений. См. get_invitations_count_and_accept для подсчёта + приём."""
        count, _ = await self.get_invitations_count_and_accept(max_accept=0)
        return count

    async def get_invitations_count_and_accept(self, max_accept: int = 0) -> tuple[int, int]:
        """
        Открывает LinkedIn, переходит на страницу приглашений, возвращает (всего приглашений, принято в этом запуске).
        Если max_accept > 0, нажимает Accept до max_accept раз с паузой 1–3 мин между нажатиями.
        При открытой странице входа возвращает (-1, 0) и не закрывает браузер.
        """
        context = await self._launch()
        page = context.pages[0] if context.pages else await context.new_page()
        close_on_exit = True

        try:
            await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(_random_delay())

            if not self.is_logged_in(page):
                log.info("invitations action=abort reason=login_required url=%s", page.url)
                close_on_exit = False
                return (-1, 0)

            await asyncio.sleep(_random_delay())
            log.info("invitations goto url=invitation-manager")
            await page.goto(
                "https://www.linkedin.com/mynetwork/invitation-manager/",
                wait_until="domcontentloaded",
                timeout=30000,
            )
            await asyncio.sleep(_random_delay())

            accept_buttons = page.get_by_role("button", name=re.compile(r"Accept|Принять", re.I))
            total_count = await accept_buttons.count()
            log.info("invitations count=%s max_accept=%s", total_count, max_accept)
            accepted = 0

            if max_accept > 0 and total_count > 0:
                to_accept = min(max_accept, total_count)
                for _ in range(to_accept):
                    first_btn = accept_buttons.first
                    try:
                        await first_btn.wait_for(state="visible", timeout=10000)
                        await first_btn.click()
                        accepted += 1
                        log.info("invitations accept_click n=%s", accepted)
                    except Exception as err:
                        log.warning("invitations accept_click error=%s", err)
                        break
                    if accepted < to_accept:
                        await asyncio.sleep(_random_delay())  # дать DOM обновиться (1–3 сек)
                        await asyncio.sleep(_random_delay_between_accepts())  # пауза между приглашениями (1–3 мин)

            return (total_count, accepted)
        finally:
            if close_on_exit:
                log.info("invitations done total=%s accepted=%s", total_count, accepted)
                await self.close()

    async def get_unread_conversations_with_messages(
        self,
        max_messages_per_chat: int = 10,
        max_conversations: int = 1,
    ) -> list[dict]:
        """
        Переходит в Messaging, открывает до max_conversations диалогов (по умолчанию 1 — последний активный),
        читает последние max_messages_per_chat сообщений в каждом.
        Возвращает список: [{conversation_id, link, messages: [{text, from_contact, sent_at, external_id}]}].
        При странице входа возвращает [] и не закрывает браузер.
        Для масштабирования: передайте max_conversations=5 или больше, чтобы обработать несколько диалогов.
        """
        context = await self._launch()
        page = context.pages[0] if context.pages else await context.new_page()
        close_on_exit = True
        result: list[dict] = []

        try:
            await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(_random_delay())
            if not self.is_logged_in(page):
                log.info("messages action=abort reason=login_required url=%s", page.url)
                close_on_exit = False
                return []

            await asyncio.sleep(_random_delay())
            log.info("messages goto url=messaging")
            await page.goto("https://www.linkedin.com/messaging/", wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(_random_delay())
            # Ждём появления карточек диалогов (вёрстка: div.msg-conversation-card)
            await page.wait_for_selector("div.msg-conversation-card", timeout=15000)
            await asyncio.sleep(2)

            # Список диалогов — карточки (без ссылок <a>, клик по div.msg-conversation-listitem__link)
            cards = page.locator("div.msg-conversation-card")
            n_cards = await cards.count()
            log.info("messages conversation_cards=%s", n_cards)
            if n_cards == 0:
                log.warning("messages no_cards_found url=%s", page.url)
                return result

            # Сначала непрочитанные (класс msg-conversation-card__convo-item-container--unread), иначе все
            unread_indices: list[int] = []
            for i in range(min(n_cards, 30)):
                try:
                    card = cards.nth(i)
                    cls = await card.get_attribute("class") or ""
                    if "msg-conversation-card__convo-item-container--unread" in cls:
                        unread_indices.append(i)
                except Exception:
                    pass
            indices_to_open = unread_indices if unread_indices else list(range(min(n_cards, 15)))
            indices_to_open = indices_to_open[:max_conversations]
            seen_urns: set[str] = set()
            log.info("messages to_open=%s (max_conversations=%s) unread_count=%s", len(indices_to_open), max_conversations, len(unread_indices))

            for idx in indices_to_open:
                try:
                    # Возвращаемся на список перед каждым диалогом (кроме первого)
                    if idx > 0:
                        await page.goto("https://www.linkedin.com/messaging/", wait_until="domcontentloaded", timeout=30000)
                        await asyncio.sleep(_random_delay())
                        cards = page.locator("div.msg-conversation-card")
                        if await cards.count() <= idx:
                            continue

                    card = cards.nth(idx)
                    # Клик по кликабельному блоку (открывает тред)
                    link_el = card.locator("div.msg-conversation-listitem__link").first
                    if await link_el.count() == 0:
                        link_el = card
                    await link_el.click()
                    await asyncio.sleep(_random_delay())
                    # Ждём перехода на тред (URL содержит thread)
                    try:
                        await page.wait_for_url("**/messaging/thread/**", timeout=10000)
                    except Exception:
                        pass
                    await asyncio.sleep(_random_delay())
                    url = page.url
                    if "messaging/thread" in url:
                        thread_part = url.split("messaging/thread")[-1].strip("/").split("/")[0].split("?")[0]
                    else:
                        thread_part = f"conversation_{uuid.uuid4().hex}"
                    if thread_part in seen_urns:
                        continue
                    seen_urns.add(thread_part)

                    # Сообщения: один элемент на сообщение — div.msg-s-event-listitem с data-event-urn (стабильный id в LinkedIn)
                    msg_containers = page.locator("div.msg-s-event-listitem[data-event-urn]")
                    count = await msg_containers.count()
                    messages: list[dict] = []
                    start = max(0, count - max_messages_per_chat)
                    for i in range(start, count):
                        try:
                            el = msg_containers.nth(i)
                            # Стабильный external_id из LinkedIn — один и тот же при повторном чтении → дедупликация в БД
                            event_urn = await el.get_attribute("data-event-urn")
                            if not event_urn:
                                continue
                            # Текст только из параграфа тела сообщения, чтобы не тянуть кнопки/счётчики ("1" и т.п.)
                            text_el = el.locator("p.msg-s-event-listitem__body").first
                            text = ""
                            if await text_el.count() > 0:
                                text = (await text_el.text_content() or "").strip()
                            if not text or text.isdigit() or len(text) < 2:
                                continue
                            if _is_linkedin_canned_reply(text):
                                continue
                            class_attr = await el.get_attribute("class") or ""
                            from_contact = "msg-s-event-listitem--other" in class_attr
                            messages.append({
                                "text": text[:5000],
                                "from_contact": from_contact,
                                "sent_at": None,
                                "external_id": event_urn,
                            })
                        except Exception:
                            continue
                    result.append({
                        "conversation_id": thread_part,
                        "link": None if thread_part.startswith("conversation_") else f"https://www.linkedin.com/messaging/thread/{thread_part}/",
                        "messages": messages,
                    })
                    log.info("messages conversation id=%s messages_count=%s", thread_part[:50], len(messages))
                except Exception as err:
                    log.warning("messages conversation_error idx=%s error=%s", idx, err)
                    continue
                await asyncio.sleep(_random_delay())

            return result
        finally:
            if close_on_exit:
                log.info("messages done conversations=%s", len(result))
                await self.close()
