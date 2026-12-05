import logging
import re
from collections.abc import Callable

from userbot.attachments import REATTACHABLE, reattach_ids
from userbot.censor import clean
from userbot.context import as_shown, is_command_like
from userbot.store import Store
from userbot.vk import CHAT_PEER_OFFSET, Incoming

log = logging.getLogger("userbot-vk")

ANTIBAN = "antiban"
PARAPHRASE_SLACK = 20
PARAPHRASE_EXTRA_WORDS = 2
PARAPHRASE_KEPT_SHARE = 0.5
VK_MESSAGE_LIMIT = 4096
# сниппет ссылки правка сохраняет сама (keep_snippets); голосовое к тексту заново не прикрепить
EDITABLE_ATTACHMENTS = (REATTACHABLE - {"audio_message"}) | {"link"}

Rewrite = Callable[[str], str | None]


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def is_rewrite_of(candidate: str, text: str, by_dictionary: str) -> bool:
    # Модель может ответить не перефразом, а отказом, предисловием или посторонним текстом. Слова, которые не тронул
    # даже словарь, перефразу менять незачем, а заметно длиннее исходного он быть не может.
    untouched = set(words(text)) & set(words(by_dictionary))
    answer = words(candidate)
    if len(answer) > len(words(text)) + PARAPHRASE_EXTRA_WORDS:
        return False
    return len(untouched & set(answer)) >= PARAPHRASE_KEPT_SHARE * len(untouched)


def paraphrase(text: str, by_dictionary: str, rewrite: Rewrite,
               command_like: Callable[[str], bool]) -> str | None:
    try:
        candidate = rewrite(text)
    except Exception as error:
        # Только имя класса: в тексте ошибки может оказаться само сообщение.
        log.warning("Модель не переписала сообщение (%s), применена словарная замена", type(error).__name__)
        return None
    if not candidate or not candidate.strip():
        return None
    if len(candidate) > min(2 * len(text) + PARAPHRASE_SLACK, VK_MESSAGE_LIMIT):
        return None
    # VK раскрывает сущности: «&#1073;ля» словарь пропустит, а в беседе это снова мат
    if clean(candidate) is not None or clean(as_shown(candidate)) is not None or command_like(candidate):
        return None
    return candidate if is_rewrite_of(candidate, text, by_dictionary) else None


# правка без attachment может снять вложения, поэтому их передают заново; то, что заново не прикрепить, правка бы
# уничтожила — такое сообщение не трогаем
def kept_attachments(message: dict) -> str | None:
    if message.get("geo"):
        return None
    for attachment in message.get("attachments") or []:
        kind = attachment["type"]
        if kind not in EDITABLE_ATTACHMENTS or kind != "link" and attachment[kind].get("id") is None:
            return None
    return reattach_ids(message)


class AntiBan:
    def __init__(self, vk, store: Store, owner_id: int, triggers_command: Callable[[str], bool],
                 rewrite: Rewrite | None = None):
        self._vk = vk
        self._store = store
        self._owner_id = owner_id
        self._triggers_command = triggers_command
        self._rewrite = rewrite

    # решается по тексту из long poll: vk_api пропускает все запросы токена через одну блокировку
    def flags(self, incoming: Incoming) -> bool:
        return (incoming.author == self._owner_id and incoming.peer_id > CHAT_PEER_OFFSET
                and self._store.get(ANTIBAN, False) and not self._command_like(incoming.text)
                and clean(incoming.text) is not None)

    # задача уходит в пул, и её исключение иначе осталось бы в непрочитанном future
    def fix(self, message_id: int) -> None:
        try:
            self._fix(message_id)
        except Exception as error:
            log.warning("Антибан: сбой на сообщении %s (%s)", message_id, type(error).__name__)

    def _fix(self, message_id: int) -> None:
        try:
            message = self._vk.message(message_id)
        except Exception as error:
            log.warning("Антибан: не удалось прочитать сообщение %s (%s)", message_id, type(error).__name__)
            return
        text = message.get("text") or ""
        by_dictionary = clean(text)
        if (by_dictionary is None or message["from_id"] != self._owner_id or message["peer_id"] <= CHAT_PEER_OFFSET
                or self._command_like(text)):
            return
        attachment = kept_attachments(message)
        if attachment is None:
            log.info("Сообщение %s в %s с вложением, которое правка потеряет, — не исправлено", message_id,
                     message["peer_id"])
            return
        fixed = by_dictionary
        if self._rewrite:
            fixed = paraphrase(text, by_dictionary, self._rewrite, self._command_like) or by_dictionary
            # модель думает секунды: за это время владелец мог сам исправить сообщение, и его правку затирать нельзя
            if (self._vk.message(message_id).get("text") or "") != text:
                return
        if self._command_like(fixed):
            log.warning("Правка сообщения %s в %s похожа на команду и не применена", message_id, message["peer_id"])
            return
        try:
            self._vk.replace_text(message["peer_id"], message_id, fixed, attachment or None)
        except Exception as error:
            log.warning("Не удалось исправить сообщение %s в %s (%s)", message_id, message["peer_id"],
                        type(error).__name__)
            return
        log.info("Сообщение %s в %s исправлено (%s)", message_id, message["peer_id"],
                 "словарь" if fixed == by_dictionary else "модель")

    def _command_like(self, text: str) -> bool:
        return is_command_like(text, self._triggers_command)
