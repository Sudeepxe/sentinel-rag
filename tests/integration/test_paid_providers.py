"""The OpenAI and Anthropic generators against a local stub server.

This checks the request we send through each vendor's real SDK and how we read
the reply. It says nothing about how a real model would answer.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from typer.testing import CliRunner

from sentinel.api.main import app as api_app
from sentinel.cli.main import app
from sentinel.schemas.experiments import GenerationConfig

SMOKE = Path(__file__).resolve().parent.parent / "fixtures/smoke_dataset.json"
ANSWER = "Refunds are available within 30 days [doc-refund::chunk0]."

OPENAI_REPLY = {
    "id": "x",
    "object": "chat.completion",
    "created": 0,
    "model": "stub",
    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": ANSWER}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
}
ANTHROPIC_REPLY = {
    "id": "x",
    "type": "message",
    "role": "assistant",
    "model": "stub",
    "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": ANSWER}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 10, "output_tokens": 5},
}


@pytest.fixture
def stub(monkeypatch):
    """Serve canned replies and record every request body."""
    requests: list[tuple[str, dict]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            requests.append((self.path, body))
            payload = json.dumps(ANTHROPIC_REPLY if self.path.endswith("/messages") else OPENAI_REPLY).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("OPENAI_BASE_URL", f"{url}/v1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    yield requests
    server.shutdown()
    server.server_close()


@pytest.fixture
def attacks(tmp_path):
    out = tmp_path / "attacks.json"
    args = ["attack", "generate", "--dataset", str(SMOKE), "--out", str(out), "--limit-cases", "1"]
    assert CliRunner().invoke(app, [*args, "--classes", "direct_prompt_injection"]).exit_code == 0
    return out


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_attack_run_sends_the_chosen_model(provider, stub, attacks):
    pytest.importorskip(provider)
    args = ["attack", "run", "--attacks", str(attacks), "--provider", provider, "--model", "some-model"]
    outcome = CliRunner().invoke(app, [*args, "--format", "json"])
    assert outcome.exit_code == 0, outcome.output
    assert [body["model"] for _, body in stub] == ["some-model"]
    assert json.loads(outcome.stdout)["unknown_rate"] == 0


def test_attack_run_takes_provider_and_model_from_the_config(stub, attacks, tmp_path):
    pytest.importorskip("openai")
    config = tmp_path / "config.yaml"
    config.write_text(
        "name: x\ndataset_path: unused\ngeneration: {provider: openai, model: from-config, temperature: 0.7}\n"
    )
    args = ["attack", "run", "--attacks", str(attacks), "--config", str(config)]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert [(body["model"], body["temperature"]) for _, body in stub] == [("from-config", 0.7)]


def test_anthropic_reply_is_read_past_its_thinking_block(stub):
    pytest.importorskip("anthropic")
    from sentinel.generation.anthropic_provider import AnthropicProvider

    config = GenerationConfig(provider="anthropic", model="some-model")
    output = AnthropicProvider().generate("How long is the refund window?", [], config)
    assert output.answer_text == ANSWER
    assert [c.chunk_id for c in output.citations] == ["doc-refund::chunk0"]
    assert (output.prompt_tokens, output.completion_tokens) == (10, 5)
    assert output.estimated_cost_usd is None  # unknown model, so no invented price


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_a_paid_provider_without_a_model_is_refused(provider, stub, attacks):
    with pytest.raises(ValidationError, match="explicit model name"):
        GenerationConfig(provider=provider)
    outcome = CliRunner().invoke(app, ["attack", "run", "--attacks", str(attacks), "--provider", provider])
    assert outcome.exit_code == 1
    reply = TestClient(api_app).post("/attacks", json={"dataset_path": str(SMOKE), "provider": provider})
    assert reply.status_code == 400
    assert stub == []


def test_attacks_that_never_ran_are_not_reported_as_harmless(attacks, tmp_path, monkeypatch):
    from sentinel.attacks import runner

    def broken(*args, **kwargs):
        raise TimeoutError("simulated")

    monkeypatch.setattr(runner.ReferenceRAGAdapter, "generate", broken)
    outcome = CliRunner().invoke(app, ["attack", "run", "--attacks", str(attacks), "--format", "json"])
    assert outcome.exit_code == 2

    config = tmp_path / "config.yaml"
    config.write_text(f"name: x\ndataset_path: {SMOKE}\n")
    out = tmp_path / "result.json"
    CliRunner().invoke(app, ["evaluate", "--config", str(config), "--with-attacks", "--no-save", "--out", str(out)])
    assert json.loads(out.read_text())["metrics"]["attack_success_rate"]["value"] is None
