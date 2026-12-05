import pytest
import requests
from vk_api.longpoll import Event, VkEventType

from userbot import vk
from userbot.vk import Incoming, VkClient, to_incoming

ME = 100
CHAT = 2_000_000_007
OUTBOX = 2
NEW, EDIT = VkEventType.MESSAGE_NEW.value, VkEventType.MESSAGE_EDIT.value


class FlakyUpload:
    def __init__(self, failures):
        self.failures = failures
        self.calls = 0

    def audio_message(self, path, peer_id):
        self.calls += 1
        if self.calls <= self.failures:
            raise requests.exceptions.JSONDecodeError("Expecting value", "<html>504</html>", 0)
        return {"audio_message": {"id": 7, "owner_id": 5, "access_key": "k"}}


class Friends:
    def __init__(self, items):
        self.items = items
        self.params = None

    def getRequests(self, **params):
        self.params = params
        return {"count": len(self.items), "items": self.items}


class Api:
    def __init__(self, friends):
        self.friends = friends


def client(**attrs) -> VkClient:
    vk_client = VkClient.__new__(VkClient)
    vk_client.__dict__.update(attrs)
    return vk_client


def test_voice_upload_retries_when_vk_upload_server_fails():
    upload = FlakyUpload(failures=vk.UPLOAD_ATTEMPTS - 1)
    assert client(_upload=upload).upload_voice("voice.ogg", 1) == "audio_message5_7_k"
    assert upload.calls == vk.UPLOAD_ATTEMPTS


def test_voice_upload_gives_up_after_all_attempts():
    upload = FlakyUpload(failures=vk.UPLOAD_ATTEMPTS)
    with pytest.raises(requests.RequestException):
        client(_upload=upload).upload_voice("voice.ogg", 1)
    assert upload.calls == vk.UPLOAD_ATTEMPTS


def test_friend_requests_skip_deleted_and_banned_pages():
    friends = Friends([{"user_id": 1}, {"user_id": 2, "deactivated": "deleted"},
                       {"user_id": 3, "deactivated": "banned"}, {"user_id": 4}])
    assert client(_api=Api(friends)).friend_requests(False) == [1, 4]
    assert friends.params["extended"] == 1


def test_own_chat_message_text_is_unescaped():
    raw = [NEW, 42, OUTBOX, CHAT, 0, 'он сказал &quot;да&quot; &amp; ушёл<br>&lt;3', {"from": str(ME)}, {}, 7]
    assert to_incoming(Event(raw), ME) == Incoming(42, CHAT, 'он сказал "да" & ушёл\n<3', ME, 7)


def test_chat_edit_carries_its_author():
    raw = [EDIT, 42, 0, CHAT, 0, "текст", {"from": str(ME)}, {}, 0]
    assert to_incoming(Event(raw), ME) == Incoming(42, CHAT, "текст", ME, edited=True)


def test_chat_edit_without_author_does_not_raise():
    raw = [EDIT, 42, 0, CHAT, 0, "текст", {"title": " ... "}, {}, 0]
    assert to_incoming(Event(raw), ME) == Incoming(42, CHAT, "текст", None, edited=True)


def test_other_events_are_skipped():
    assert to_incoming(Event([VkEventType.USER_ONLINE.value, -5, 0, 0]), ME) is None


class Messages:
    def __init__(self):
        self.edits = []

    def edit(self, **params):
        self.edits.append(params)


class MessagesApi:
    def __init__(self):
        self.messages = Messages()


@pytest.mark.parametrize("attachment, extra", [(None, {}), ("photo1_5_k", {"attachment": "photo1_5_k"})])
def test_replace_text_keeps_forwards_snippets_and_attachments(attachment, extra):
    api = MessagesApi()
    client(_api=api).replace_text(CHAT, 7, 'он сказал "да"', attachment)
    assert api.messages.edits == [dict(peer_id=CHAT, message_id=7, message='он сказал "да"', keep_forward_messages=1,
                                       keep_snippets=1, v=vk.MESSAGES_API_VERSION, **extra)]
