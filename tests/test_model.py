"""The model's summary is checked against the tree before anyone hears it."""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from doubles import RecordingBrowser
from sra.agent import Agent
from sra.goal import NOTHING
from sra.model import ModelSummariser, check
from sra.summarise import SummaryError


def test_left_out_controls_are_added_by_name(tree) -> None:
    result = check("A contact form. Type your Full name [e17] and press Send message [e22].", tree)
    assert "[e" not in result.text
    added = {n.name for n in result.added}
    assert {"Email address", "Topic", "Your message", "Search"} <= added
    assert not {"Full name", "Send message"} & added
    assert all(name in result.text for name in added)
    assert "Email address, required" in result.text


def test_sentence_about_an_invented_control_is_removed(tree) -> None:
    result = check("Press Pay now [e500] to finish. Press Send message [e22].", tree)
    assert "Pay now" not in result.text
    assert result.invented == ("e500",)


def test_name_ending_in_a_question_mark_goes_with_its_sentence(tree) -> None:
    result = check("Open Where is my order? [e500] for help. Press Send message [e22].", tree)
    assert "Where is my order" not in result.text


def test_wrong_name_on_a_real_reference_does_not_count(tree) -> None:
    result = check("Press Cancel [e22] to leave.", tree)
    assert "Send message" in {n.name for n in result.added}


@pytest.fixture
def endpoint():
    """A local HTTP server speaking the chat completions format."""
    seen: list[dict] = []
    reply = {"status": 200, "content": "A contact form. Press Send message [e22]."}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(reply["status"])
            self.end_headers()
            message = {"choices": [{"message": {"content": reply["content"]}}]}
            self.wfile.write(json.dumps(message).encode())

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", seen, reply
    server.shutdown()
    server.server_close()


def test_request_carries_the_tree_but_not_what_the_user_typed(tree, endpoint) -> None:
    url, seen, _ = endpoint
    browser = RecordingBrowser(tree)
    browser.fill("e17", "Ada Lovelace")
    text = ModelSummariser(url, "m", "").summarise(browser.read())
    sent = seen[0]["messages"][1]["content"]
    assert "[e22] button, Send message" in sent
    assert "Ada Lovelace" not in sent
    assert text.startswith("A contact form.")


def test_failed_model_is_announced_and_rules_take_over(tree, endpoint) -> None:
    url, _, reply = endpoint
    reply["status"] = 500
    agent = Agent(RecordingBrowser(tree), ModelSummariser(url, "m", ""))
    agent.open(tree.url)
    said = agent.handle("I have to send you a message")
    assert said.startswith("The summary model did not answer")
    assert "Send message" in said
    assert agent.model_failures == 1


def test_goal_answer_is_worded_from_the_tree_not_by_the_model(tree, endpoint) -> None:
    url, seen, reply = endpoint
    reply["content"] = "e20, e500, e26 because of the Pay now button"
    said = ModelSummariser(url, "m", "").answer(tree, "I want to complain")
    assert "I want to complain" in seen[0]["messages"][1]["content"]
    # e20 is one field of the form, so the whole form is described
    assert "Your message, required" in said and "Email address, required" in said
    assert "Link Privacy." in said
    assert "Pay now" not in said


def test_goal_answer_none_and_nonsense(tree, endpoint) -> None:
    url, _, reply = endpoint
    reply["content"] = "none"
    assert ModelSummariser(url, "m", "").answer(tree, "Fly to the moon") == NOTHING
    reply["content"] = "I would be happy to help!"
    with pytest.raises(SummaryError):
        ModelSummariser(url, "m", "").answer(tree, "Fly to the moon")


def test_missing_settings_say_what_to_do(monkeypatch) -> None:
    monkeypatch.delenv("SRA_MODEL_BASE_URL", raising=False)
    with pytest.raises(SummaryError, match="--offline"):
        ModelSummariser()


@pytest.mark.gpu
@pytest.mark.skipif(not os.environ.get("SRA_MODEL_BASE_URL"), reason="SRA_MODEL_BASE_URL not set")
def test_served_model_covers_the_contact_page(tree) -> None:
    text = ModelSummariser().summarise(tree)
    for node in tree.fields() + tree.by_role("button"):
        assert node.name in text
