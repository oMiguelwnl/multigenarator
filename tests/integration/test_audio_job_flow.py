"""Integration coverage for the shipped Phase 4 audio runtime path."""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from support.audio import SILENT_MP3
from support.text import use_mechanical_text_validation
from typer.testing import CliRunner

import multilang.runtime as runtime_module
from multilang.cli import create_app
from multilang.db.models import AudioAssetModel, GenerationJob
from multilang.domain.jobs import SupportedLanguage
from multilang.runtime import build_runtime_service
from multilang.services.audio_synthesis import AudioSynthesisAdapter, AudioSynthesisResponse
from multilang.services.audio_voice_registry import get_voice_registry
from multilang.settings import Settings

runner = CliRunner()


class FileWritingAudioAdapter(AudioSynthesisAdapter):
    def available_voice_ids(self) -> set[str] | None:
        return None

    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = SILENT_MP3
        output_path.write_bytes(payload)
        return AudioSynthesisResponse(storage_path=output_path, byte_size=len(payload), duration_ms=800)


class FakeAzureSpeechAdapter(AudioSynthesisAdapter):
    instances: ClassVar[list[FakeAzureSpeechAdapter]] = []

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.calls: list[Path] = []
        type(self).instances.append(self)

    def available_voice_ids(self) -> set[str] | None:
        return {get_voice_registry()[SupportedLanguage.EN].preferred.voice_id}

    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse:
        self.calls.append(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = SILENT_MP3
        output_path.write_bytes(payload)
        return AudioSynthesisResponse(storage_path=output_path, byte_size=len(payload), duration_ms=800)


def write_word_list(tmp_path: Path, *items: str) -> Path:
    path = tmp_path / "words.txt"
    path.write_text("\n".join(items), encoding="utf-8")
    return path


def write_lookup_index(tmp_path: Path, *terms: str, language_code: str = "en") -> Path:
    index_path = tmp_path / "lexicon" / language_code / "lexical-index.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps(
            {
                term: {
                    "term": term,
                    "display_form": term,
                    "lemma": term,
                    "definitions": [f"a synthetic test item identified as {term}"],
                    "definition_language": "en",
                    "ipa": f"/{term}/",
                    "source": "manual",
                }
                for term in terms
            }
        ),
        encoding="utf-8",
    )
    return index_path.parent.parent


def test_generate_command_default_runtime_uses_azure_audio_adapter(
    tmp_path: Path, monkeypatch
) -> None:
    database_path = tmp_path / "audio-runtime.db"
    lexicon_dir = write_lookup_index(tmp_path, "wash")
    source = write_word_list(tmp_path, "wash")
    FakeAzureSpeechAdapter.instances.clear()
    monkeypatch.setattr(runtime_module, "AzureSpeechAdapter", FakeAzureSpeechAdapter)
    # This audio integration exercises the shipped deterministic text fallback;
    # loading external NLP models belongs to the separate morphology tests.
    use_mechanical_text_validation(monkeypatch)
    service = build_runtime_service(
        Settings(
            _env_file=None,
            database_url=f"sqlite+pysqlite:///{database_path}",
            lexicon_data_dir=lexicon_dir,
            audio_storage_dir=tmp_path / "audio",
            audio_provider="azure",
            audio_fallback_providers=[],
            text_generation_provider="local",
            translation_provider="local",
            azure_speech_key="key",
            azure_speech_region="eastus",
            tatoeba_enabled=False,
        ),
    )
    app = create_app(service=service)

    first_result = runner.invoke(
        app,
        [
            "generate",
            "--language",
            "en",
            "--source",
            "word-list",
            "--input-file",
            str(source),
        ],
    )

    session = Session(create_engine(f"sqlite+pysqlite:///{database_path}"))
    try:
        job = session.scalar(select(GenerationJob))
        assert job is not None
        first_assets = list(session.scalars(select(AudioAssetModel).order_by(AudioAssetModel.asset_kind.asc())))
        assert {asset.asset_kind for asset in first_assets} == {"word", "sentence"}
        first_paths = [asset.storage_path for asset in first_assets]

        second_result = runner.invoke(
            app,
            [
                "generate",
                "--language",
                "en",
                "--source",
                "word-list",
                "--input-file",
                str(source),
                "--resume",
                job.id,
            ],
        )

        assert second_result.exit_code == 0
        assert "audio_reused_items=2" in second_result.output
        session.expire_all()
        second_assets = list(session.scalars(select(AudioAssetModel).order_by(AudioAssetModel.asset_kind.asc())))
        assert len(second_assets) == 2
        assert [asset.storage_path for asset in second_assets] == first_paths
        assert session.scalar(select(func.count()).select_from(AudioAssetModel)) == 2
        for asset in second_assets:
            assert Path(asset.storage_path).read_bytes() == SILENT_MP3
    finally:
        session.close()

    assert first_result.exit_code == 0
    assert "audio_processed_items=2" in first_result.output
    assert "fallback_audio_items=0" in first_result.output
    assert len(FakeAzureSpeechAdapter.instances) == 1
    assert len(FakeAzureSpeechAdapter.instances[0].calls) == 2
