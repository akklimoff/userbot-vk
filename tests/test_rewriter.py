from types import SimpleNamespace

from userbot.rewriter import ClaudeRewriter


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def create(self, **request):
        self.requests.append(request)
        return self.response


def reply(*texts, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=t) for t in texts])


def rewriter(response):
    messages = FakeMessages(response)
    return ClaudeRewriter(SimpleNamespace(messages=messages), "claude-haiku-4-5"), messages


def test_rewritten_text_is_returned_without_surrounding_whitespace():
    claude, _ = rewriter(reply("\n да надоел уже \n"))
    assert claude.rewrite("да заебал уже") == "да надоел уже"


def test_message_is_sent_as_data_to_the_configured_model():
    claude, messages = rewriter(reply("ок"))
    claude.rewrite("да заебал уже")
    request = messages.requests[0]
    assert request["model"] == "claude-haiku-4-5"
    assert request["messages"] == [{"role": "user", "content": "да заебал уже"}]


def test_request_has_no_parameters_haiku_4_5_rejects():
    claude, messages = rewriter(reply("ок"))
    claude.rewrite("да заебал уже")
    assert not {"output_config", "thinking"} & messages.requests[0].keys()


def test_refusal_gives_nothing():
    claude, _ = rewriter(reply("не буду", stop_reason="refusal"))
    assert claude.rewrite("да заебал уже") is None


def test_truncated_answer_gives_nothing():
    claude, _ = rewriter(reply("да надо", stop_reason="max_tokens"))
    assert claude.rewrite("да заебал уже") is None


def test_answer_without_text_gives_nothing():
    claude, _ = rewriter(SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="thinking")]))
    assert claude.rewrite("да заебал уже") is None
