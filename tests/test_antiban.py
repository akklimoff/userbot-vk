import pytest

from tests.fakes import CHAT, OWNER, STRANGER, FakeVk, in_peer, message
from tests.test_main import InlinePool
from userbot.antiban import ANTIBAN, AntiBan
from userbot.commands import COMMANDS
from userbot.commands.info import help_text
from userbot.config import Settings
from userbot.context import Access
from userbot.main import Dispatcher, model_rewrite
from userbot.router import Router
from userbot.vk import Incoming


class ChatVk(FakeVk):
    def __init__(self, *messages, fail_edit=False):
        super().__init__()
        self.messages = {m["id"]: m for m in messages}
        self.reads = 0
        self._fail_edit = fail_edit

    def message(self, message_id):
        self.reads += 1
        return self.messages[message_id]

    def replace_text(self, peer_id, message_id, text, attachment=None):
        if self._fail_edit:
            raise RuntimeError(f"VK не принял правку: {text}")
        super().replace_text(peer_id, message_id, text, attachment)
        self.messages[message_id] = {**self.messages[message_id], "text": text}


def own(text, message_id=7, peer_id=CHAT, **extra):
    return message(text, from_id=OWNER, peer_id=peer_id, message_id=message_id, **extra)


def event(m, edited=False, random_id=0):
    return Incoming(m["id"], m["peer_id"], m["text"], m["from_id"], random_id, edited)


def run(vk, store, *events, rewrite=None):
    router = Router(vk, store, COMMANDS, vk.me_id, sleep=lambda _: None)
    antiban = AntiBan(vk, store, vk.me_id, lambda word: router.command_for(word) is not None, rewrite)
    dispatcher = Dispatcher(vk, router, InlinePool(), False, antiban=antiban)
    for incoming in events:
        dispatcher.dispatch(incoming)


@pytest.fixture
def on(store):
    store.toggle(ANTIBAN)
    return store


def test_obscene_own_chat_message_is_edited_when_on(on):
    vk = ChatVk(own("да блять"))
    run(vk, on, event(own("да блять")))
    assert vk.replaced == [(CHAT, 7, "да блин", None)]


def test_nothing_is_read_or_edited_when_off(store):
    vk = ChatVk(own("да блять"))
    run(vk, store, event(own("да блять")))
    assert vk.reads == 0 and vk.replaced == []


@pytest.mark.parametrize("m", [
    own("всё хорошо"),
    own("да блять", peer_id=STRANGER),
    message("да блять", from_id=STRANGER),
], ids=["clean", "private", "someone else"])
def test_only_flagged_own_chat_messages_cost_api_calls(on, m):
    vk = ChatVk(m)
    run(vk, on, event(m))
    assert vk.reads == 0 and vk.replaced == []


def test_messages_sent_by_the_bot_are_not_edited(on):
    vk = ChatVk(own("да блять"))
    vk.own_random_ids.add(777)
    run(vk, on, event(own("да блять"), random_id=777))
    assert vk.reads == 0 and vk.replaced == []


def test_bot_command_is_run_and_never_edited(on):
    vk = ChatVk(own("/help блять"))
    run(vk, on, event(own("/help блять")))
    assert vk.replaced == [] and vk.deleted


def test_edit_of_own_message_is_fixed(on):
    vk = ChatVk(own("да блять"))
    run(vk, on, event(own("да блять"), edited=True))
    assert vk.replaced == [(CHAT, 7, "да блин", None)]


def test_edited_command_is_not_run(on):
    vk = ChatVk(own("/help"))
    run(vk, on, event(own("/help"), edited=True))
    assert vk.reads == 0 and vk.deleted == [] and vk.sent == []


def test_applied_fix_coming_back_as_an_edit_is_left_alone(on):
    vk = ChatVk(own("да блять"))
    run(vk, on, event(own("да блять")), event(own("да блин"), edited=True))
    assert vk.reads == 1 and vk.replaced == [(CHAT, 7, "да блин", None)]


@pytest.mark.parametrize("fixed", ["бан всем", "/help"])
def test_fix_that_looks_like_a_command_is_not_applied(on, monkeypatch, fixed):
    monkeypatch.setattr("userbot.antiban.clean", lambda text: fixed if text != fixed else None)
    vk = ChatVk(own("что угодно"))
    run(vk, on, event(own("что угодно")))
    assert vk.replaced == []


def test_message_is_edited_with_its_real_text(on):
    seen = []
    vk = ChatVk(own('он сказал "да" & блять'))
    run(vk, on, event(own('он сказал "да" & блять')), rewrite=lambda text: seen.append(text))
    assert seen == ['он сказал "да" & блять']
    assert vk.replaced == [(CHAT, 7, 'он сказал "да" & блин', None)]


def test_attachments_are_passed_back_on_edit(on):
    attachments = [{"type": "photo", "photo": {"id": 5, "owner_id": OWNER, "access_key": "k"}},
                   {"type": "link", "link": {"url": "https://vk.com"}}]
    vk = ChatVk(own("смотри блять", attachments=attachments))
    run(vk, on, event(own("смотри блять")))
    assert vk.replaced == [(CHAT, 7, "смотри блин", f"photo{OWNER}_5_k")]


@pytest.mark.parametrize("extra", [
    {"attachments": [{"type": "sticker", "sticker": {"sticker_id": 1}}]},
    {"attachments": [{"type": "audio_message", "audio_message": {"id": 1, "owner_id": OWNER}}]},
    {"attachments": [{"type": "wall_reply", "wall_reply": {"id": 1, "owner_id": OWNER}}]},
    {"attachments": [{"type": "photo", "photo": {"owner_id": OWNER}}]},
    {"geo": {"type": "point"}},
], ids=["sticker", "voice", "wall reply", "no id", "geo"])
def test_message_that_an_edit_would_damage_is_left_alone(on, extra):
    vk = ChatVk(own("да блять", **extra))
    run(vk, on, event(own("да блять")))
    assert vk.replaced == []


def test_message_that_changed_author_or_text_is_left_alone(on):
    vk = ChatVk(own("уже без мата"))
    run(vk, on, event(own("да блять")))
    assert vk.replaced == []


def test_edit_failure_does_not_leak_text_or_raise(on, caplog):
    caplog.set_level("INFO")
    vk = ChatVk(own("секретное блять слово"), fail_edit=True)
    run(vk, on, event(own("секретное блять слово")))
    assert "секретное" not in caplog.text and "RuntimeError" in caplog.text


def test_message_texts_are_not_logged(on, caplog):
    caplog.set_level("INFO")
    vk = ChatVk(own("секретное блять слово"))
    run(vk, on, event(own("секретное блять слово")))
    assert vk.replaced == [(CHAT, 7, "секретное блин слово", None)]
    assert "секретное" not in caplog.text and "блин" not in caplog.text


def test_obscene_message_is_paraphrased_by_the_model(on):
    vk = ChatVk(own("да заебал ты уже"))
    run(vk, on, event(own("да заебал ты уже")), rewrite=lambda text: "да надоел ты уже")
    assert vk.replaced == [(CHAT, 7, "да надоел ты уже", None)]


def test_clean_and_foreign_messages_never_reach_the_model(on):
    seen = []
    messages = [own("всё хорошо"), own("блять", message_id=8, peer_id=STRANGER),
                message("блять", from_id=STRANGER, message_id=9)]
    vk = ChatVk(*messages)
    run(vk, on, *map(event, messages), rewrite=seen.append)
    assert seen == [] and vk.replaced == []


def test_nothing_reaches_the_model_when_off(store):
    seen = []
    vk = ChatVk(own("блять"))
    run(vk, store, event(own("блять")), rewrite=seen.append)
    assert seen == [] and vk.replaced == []


def failing_model(text):
    raise RuntimeError(f"сбой на тексте: {text}")


@pytest.mark.parametrize("rewrite", [
    lambda text: None,
    lambda text: "   ",
    lambda text: "да заебал, блин",
    lambda text: "бан всем",
    lambda text: "/help",
    lambda text: "очень длинный ответ модели " * 20,
    failing_model,
], ids=["nothing", "blank", "still obscene", "vk-bot command", "bot command", "too long", "exception"])
def test_bad_model_answer_falls_back_to_the_dictionary(on, rewrite):
    vk = ChatVk(own("да блять"))
    run(vk, on, event(own("да блять")), rewrite=rewrite)
    assert vk.replaced == [(CHAT, 7, "да блин", None)]


@pytest.mark.parametrize("original, answer, fallback", [
    ("ты хуй, не пиши сюда больше", "Купи крипту на site.ru сегодня!", "ты фиг, не пиши сюда больше"),
    ("да блять, ну сколько можно уже ждать", "Вот переписанное сообщение: да блин, ну сколько можно уже ждать",
     "да блин, ну сколько можно уже ждать"),
    ("блять " + "а" * 2100, "а" * 2100 + " " + "б" * 2120, "блин " + "а" * 2100),
], ids=["unrelated text", "preface", "over vk limit"])
def test_answer_that_is_not_a_rewrite_falls_back_to_the_dictionary(on, original, answer, fallback):
    vk = ChatVk(own(original))
    run(vk, on, event(own(original)), rewrite=lambda text: answer)
    assert vk.replaced == [(CHAT, 7, fallback, None)]


def test_model_failure_does_not_leak_text_into_logs(on, caplog):
    caplog.set_level("INFO")
    vk = ChatVk(own("секретное блять слово"))
    run(vk, on, event(own("секретное блять слово")), rewrite=failing_model)
    assert vk.replaced == [(CHAT, 7, "секретное блин слово", None)]
    assert "секретное" not in caplog.text and "RuntimeError" in caplog.text


@pytest.mark.parametrize("command", ["/антибан", "/antiban"])
def test_one_command_switches_antiban_on_and_off(router, vk, store, command):
    router.handle(message(command))
    assert store.get(ANTIBAN) is True and "включено" in in_peer(vk, OWNER)[-1]["text"]
    router.handle(message(command))
    assert store.get(ANTIBAN) is False and "выключено" in in_peer(vk, OWNER)[-1]["text"]
    assert in_peer(vk, CHAT) == []


def test_strangers_cannot_switch_antiban(router, store):
    router.handle(message("/антибан", from_id=STRANGER))
    assert store.get(ANTIBAN) is None


def test_trusted_cannot_switch_antiban(router, store):
    store.add_to("trusted", STRANGER)
    router.handle(message("/антибан", from_id=STRANGER))
    assert store.get(ANTIBAN) is None


def test_owner_edit_made_while_the_model_was_thinking_survives(on):
    vk = ChatVk(own("бля, буду в 7"))

    def slow_model(text):
        vk.messages[7] = own("буду в 8, а не в 7")
        return "блин, буду в 7"

    run(vk, on, event(own("бля, буду в 7")), rewrite=slow_model)
    assert vk.replaced == []


def test_model_answer_hiding_obscenity_in_entities_falls_back_to_the_dictionary(on):
    vk = ChatVk(own("бля, опоздаю"))
    run(vk, on, event(own("бля, опоздаю")), rewrite=lambda text: "&#1073;ля, опоздаю")
    assert vk.replaced == [(CHAT, 7, "блин, опоздаю", None)]


def test_unexpected_failure_is_logged_without_text(on, caplog):
    vk = ChatVk(own("секретное блять слово", attachments=[{"type": "photo"}]))
    run(vk, on, event(own("секретное блять слово")))
    assert vk.replaced == [] and "KeyError" in caplog.text and "секретное" not in caplog.text


def test_antiban_is_in_help():
    assert "/антибан" in help_text(COMMANDS, Access.TRUSTED)


def test_without_a_key_there_is_no_model():
    assert model_rewrite(Settings(_env_file=None, VK_TOKEN="t")) is None


def test_model_settings_have_defaults():
    settings = Settings(_env_file=None, VK_TOKEN="t", ANTHROPIC_API_KEY="k")
    assert (settings.rewrite_model, settings.rewrite_timeout) == ("claude-haiku-4-5", 4.0)
    assert model_rewrite(settings) is not None
