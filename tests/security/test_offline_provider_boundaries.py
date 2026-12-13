"""Offline settings must stop external operations before crossing SDK boundaries."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from multilang.services.azure_speech_adapter import AzureSpeechAdapter
from multilang.services.provider_text_adapters import (
    GoogleTranslateAdapter,
    _deepl_translator,
    _google_translator,
)
from multilang.services.text_generation import SentenceTranslationRequest
from multilang.settings import Settings
from multilang.studio.connections import ConnectionConfig, ConnectionStore
from multilang.studio.server import create_studio_app


@pytest.mark.parametrize("flag", ["MULTILANG_FORBID_NETWORK", "MULTILANG_FORBID_PROVIDERS"])
def test_real_translation_factories_refuse_before_sdk_construction(monkeypatch, flag):
    monkeypatch.setenv(flag, "1")
    for factory in (lambda: _deepl_translator("fixture"),
                    lambda: _google_translator(source="auto", target="pt")):
        with pytest.raises(RuntimeError, match="disabled"):
            factory()


@pytest.mark.parametrize("flag", ["MULTILANG_FORBID_NETWORK", "MULTILANG_FORBID_PROVIDERS"])
def test_google_factory_cannot_reuse_real_client_after_offline_flag(monkeypatch, flag):
    from multilang.services import provider_text_adapters as adapters

    monkeypatch.setenv(flag, "1")
    calls = []
    monkeypatch.setattr(adapters, "_google_translator", lambda **_: SimpleNamespace(
        translate=lambda _: calls.append("translate") or "fixture"
    ))
    adapter = GoogleTranslateAdapter()
    request = SentenceTranslationRequest(sentence="hello", translation_target_language="pt")
    with pytest.raises(RuntimeError, match="disabled"):
        adapter.translate_sentence(request)
    assert calls == []


@pytest.mark.parametrize("flag", ["MULTILANG_FORBID_NETWORK", "MULTILANG_FORBID_PROVIDERS"])
def test_azure_refuses_before_sdk_or_file_creation(monkeypatch, tmp_path, flag):
    monkeypatch.setenv(flag, "1")
    calls = []

    def inventory(*args, **kwargs):
        calls.append("inventory")
        raise AssertionError("offline inventory attempted")

    # Explicitly injected SDKs are test doubles. The default adapter must refuse
    # before accessing a real SDK or creating an output directory.
    real_adapter = AzureSpeechAdapter(
        Settings(_env_file=None, azure_speech_key="fixture", azure_speech_region="eastus"),
    )
    real_adapter._urlopen = inventory  # tripwire: never reach the real transport
    with pytest.raises(RuntimeError, match="disabled"):
        real_adapter.fetch_voice_inventory()
    with pytest.raises(RuntimeError, match="disabled"):
        real_adapter.fetch_voice_inventory_for_locale("en-US")
    destination = tmp_path / "missing" / "audio.mp3"
    with pytest.raises(RuntimeError, match="disabled"):
        real_adapter.synthesize(
            ssml_text="hello", voice_id="en-US-JennyNeural", locale="en-US",
            output_path=destination, audio_format="audio-24khz-48kbitrate-mono-mp3",
        )
    assert not destination.parent.exists()
    assert calls == []


def test_azure_inventory_guard_is_independent_of_sdk_injection(monkeypatch):
    monkeypatch.setenv("MULTILANG_FORBID_NETWORK", "1")
    adapter = AzureSpeechAdapter(
        Settings(_env_file=None, azure_speech_key="fixture", azure_speech_region="eastus"),
        speechsdk_module=SimpleNamespace(),
    )
    adapter._urlopen = lambda *_args, **_kwargs: pytest.fail("inventory transport called")
    with pytest.raises(RuntimeError, match="disabled"):
        adapter.fetch_voice_inventory()


@pytest.mark.parametrize(
    "flag,expected_status", [("MULTILANG_FORBID_NETWORK", 503),
                             ("MULTILANG_FORBID_PROVIDERS", 200)],
)
def test_studio_database_probe_only_blocks_network_flag(monkeypatch, tmp_path, flag, expected_status):
    monkeypatch.delenv("MULTILANG_FORBID_NETWORK", raising=False)
    monkeypatch.delenv("MULTILANG_FORBID_PROVIDERS", raising=False)
    monkeypatch.setenv(flag, "1")
    monkeypatch.setattr(
        ConnectionStore, "load", lambda _: ConnectionConfig(
            database_url="postgresql+psycopg://fixture@localhost/test"
        ),
    )
    from multilang.studio import server

    calls = []
    class Engine:
        def connect(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, *_args):
            return None

        def dispose(self):
            return None

    monkeypatch.setattr(
        server, "create_engine", lambda *args, **kwargs: calls.append(args) or Engine()
    )
    origin = "http://127.0.0.1:8765"
    with TestClient(create_studio_app(root=tmp_path, token="fixture"),
                    base_url=origin, headers={"Origin": origin}) as client:
        assert client.post("/studio-api/session", json={"token": "fixture"}).status_code == 200
        response = client.post("/studio-api/check/database")
        assert response.status_code == expected_status
    assert len(calls) == (0 if flag == "MULTILANG_FORBID_NETWORK" else 1)