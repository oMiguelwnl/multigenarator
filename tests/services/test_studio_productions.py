from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from multilang.studio.productions import ProductionService, production_router


def setup_service(root, run):
    service = ProductionService(root, run_command=run)
    app = FastAPI()
    app.include_router(production_router(service))
    return service, TestClient(app)


def test_highlights_default_to_study_language(tmp_path):
    calls = []
    service, client = setup_service(tmp_path, lambda args, observe: calls.append(args))
    payload = dict(id=str(uuid4()), name="Musgrave", language="de", kind="highlights",
                   sourceExtension="txt", sourceText="Pflock", highlightInput="vocabulary")
    response = client.post("/studio-api/productions", json=payload)
    service.close()
    assert response.status_code == 202
    assert response.json()["supportLanguage"] == "de"
    assert "--support-language" not in calls[0]
    assert calls[0][calls[0].index("--highlight-input") + 1] == "vocabulary"


def test_file_generation_runs_once_and_reopens_export(tmp_path):
    job_id = str(uuid4())
    calls = []

    def run(args, observe):
        calls.append(args)
        if args[0] == "generate":
            source = Path(args[args.index("--input-file") + 1])
            assert source.read_text(encoding="utf-8") == "bonjour"
            assert args[args.index("--support-language") + 1] == "es"
            observe("job_id=" + job_id)
        else:
            output = Path(args[args.index("--output-dir") + 1]) / (job_id + ".apkg")
            output.write_bytes(b"offline-fixture")
            observe(f"artifact_path={output}")
            observe("card_count=1")

    service, client = setup_service(tmp_path, run)
    payload = dict(id=str(uuid4()), name="Francês", language="fr", supportLanguage="es",
                   kind="word-list", sourceText="bonjour", sourceExtension="txt")
    endpoint = "/studio-api/productions"
    assert client.post(endpoint, json=payload).status_code == 202
    service.close()
    service, client = setup_service(tmp_path, run)
    assert client.post(endpoint, json=payload).json()["status"] == "completed"
    assert client.post(endpoint, json=payload | {"name": "Alterada"}).status_code == 409
    result = client.get(endpoint).json()[0]
    assert result["jobId"] == job_id and result["canDownload"]
    assert service.resolve_package(UUID(payload["id"])).read_bytes() == b"offline-fixture"
    service.resolve_package(UUID(payload["id"])).unlink()
    assert not client.get(endpoint).json()[0]["canDownload"]
    assert not client.get(f"{endpoint}/{payload['id']}").json()["canDownload"]
    assert len(calls) == 2
    assert not list(tmp_path.rglob("source.txt"))
    service.close()


def test_repair_rebuilds_snapshots_once_without_replaying_upload(tmp_path):
    job_id = str(uuid4())
    calls = []
    endpoint = "/studio-api/productions"
    payload = dict(id=str(uuid4()), name="Personal", language="fr", supportLanguage="en",
                   kind="word-list", sourceExtension="txt", sourceText="private vocabulary")

    def run(args, observe):
        calls.append(args)
        if args[0] == "generate":
            observe(f"job_id={job_id}")
            raise RuntimeError(payload["sourceText"])
        if args[0] == "export":
            dest = Path(args[args.index("--output-dir") + 1]) / f"{job_id}.apkg"
            dest.write_bytes(b"repaired")
            observe(f"artifact_path={dest}")
            observe("card_count=1")

    service, client = setup_service(tmp_path, run)
    assert client.post(endpoint, json=payload).status_code == 202
    service.close()
    receipt = next(tmp_path.rglob("receipt.json"))
    assert payload["sourceText"] not in receipt.read_text(encoding="utf-8")
    assert not list(tmp_path.rglob("source.txt"))
    # A crash can interrupt cleanup after the terminal receipt was written.
    (receipt.parent / "source.txt").write_text(payload["sourceText"])
    service, client = setup_service(tmp_path, run)
    assert not (receipt.parent / "source.txt").exists()
    detail = f"{endpoint}/{payload['id']}"
    assert client.get(detail).json()["status"] == "failed"
    attempt = {"id": str(uuid4())}
    assert client.post(detail + "/repair", json=attempt).status_code == 202
    service.close()
    assert client.post(detail + "/repair", json=attempt).json()["status"] == "completed"
    assert [args[0] for args in calls] == ["generate", "repair-text", "synthesize-audio", "export"]
    assert "--missing-only" in calls[2]
    assert "--refresh-snapshots" in calls[3]
    assert service.resolve_package(UUID(payload["id"])).read_bytes() == b"repaired"


@pytest.mark.parametrize("export_lines", [
    [], ["card_count=0"], ["card_count=1", "export_status=partial"],
    ["card_count=1", "artifact_path=elsewhere.apkg"],
])
def test_unconfirmed_export_never_becomes_downloadable(tmp_path, export_lines):
    def run(args, observe):
        path = Path(args[args.index("--output-path") + 1])
        path.write_bytes(b"old artifact")
        observe(f"artifact_path={path}")
        for line in export_lines:
            observe(line)

    service, client = setup_service(tmp_path, run)
    payload = dict(id=str(uuid4()), name="Sounds", language="pl", supportLanguage="pt", kind="phonetics")
    assert client.post("/studio-api/productions", json=payload).status_code == 202
    service.close()
    result = client.get("/studio-api/productions").json()[0]
    assert result["status"] == "failed" and not result["canDownload"]


def test_rejects_incompatible_requests_before_scheduling(tmp_path):
    service, client = setup_service(tmp_path, lambda *_: None)
    base = dict(id=str(uuid4()), name="Deck", language="en", supportLanguage="pt")
    for extra in [
        {"kind": "word-list"},
        {"kind": "highlights", "sourceText": "test", "sourceExtension": "../../file"},
        {"kind": "frequency", "language": "la"},
        {"kind": "foundations", "language": "ja", "supportLanguage": "es"},
        {"kind": "highlights", "language": "ko", "highlightInput": "vocabulary",
         "sourceText": "x", "sourceExtension": "txt"},
    ]:
        assert client.post("/studio-api/productions", json=base | extra).status_code == 422
    assert client.get("/studio-api/productions").json() == []
    service.close()


def test_catalog_routes_parse_with_the_registered_cli(tmp_path):
    from typer.main import get_command

    from multilang.cli import app
    from multilang.domain.jobs import SupportedLanguage

    cli = get_command(app)
    job_id = str(uuid4())

    def parse_only(args, observe):
        command = cli.commands[args[0]]
        tokens = args[1:]
        if args[0] == "korean-foundations":
            command = command.commands[tokens[0]]
            tokens = tokens[1:]
        with command.make_context(args[0], tokens) as ctx:
            if args[0] == "generate":
                observe(f"job_id={job_id}")
                return
            if args[0] == "korean-foundations":
                destination = Path(ctx.params["output"])
                observe("export_status=written")
            elif args[0] in {"export", "export-latin-mvp"}:
                name = "latin-mvp-50.apkg" if args[0] == "export-latin-mvp" else f"{job_id}.apkg"
                destination = Path(ctx.params["output_dir"]) / name
            else:
                destination = Path(ctx.params["output_path"])
            destination.write_bytes(b"fixture")
            observe(f"artifact_path={destination}")
            observe("card_count=1")

    endpoint = "/studio-api/productions"
    service, client = setup_service(tmp_path, parse_only)
    catalog = client.get(endpoint + "/catalog").json()
    service.close()
    assert set(catalog) == {lang.value for lang in SupportedLanguage}
    assert set(catalog["ko"]) == {"word-list", "highlights", "foundations", "phonetics"}
    assert set(catalog["la"]) == {"word-list", "highlights", "latin"}
    for language, kinds in catalog.items():
        for kind in kinds:
            service, client = setup_service(tmp_path / language / kind, parse_only)
            body = dict(id=str(uuid4()), name="Test", language=language, supportLanguage="pt", kind=kind)
            if kind in {"word-list", "highlights"}:
                body.update(sourceExtension="txt", sourceText="private")
            if kind == "frequency":
                body.update(level=2)
            if kind == "highlights" and language in {"zh", "la"}:
                body.update(highlightInput="vocabulary")
            assert client.post(endpoint, json=body).status_code == 202
            service.close()
            result = client.get(f"{endpoint}/{body['id']}").json()
            assert result["canDownload"], (language, kind, result)


@pytest.mark.parametrize("action", ["repair", "partial"])
def test_final_review_counts_pause_export_and_preserve_job_on_restart(tmp_path, action):
    job = str(uuid4())
    calls = []

    def run(args, observe):
        calls.append(args)
        if args[0] == "generate":
            observe(f"job_id={job}")
            observe("text_processed_items=100")
            observe("accepted_text_items=81")
            observe("review_required_text_items=19")
            observe('studio_metrics={"alternativesAccepted":4,"audioReduced":true,"audio":162}')
            observe("failed_audio_items=0")
        elif args[0] == "repair-text":
            observe("text_processed_items=19")
            observe("accepted_text_items=19")
            observe("review_required_text_items=0")
        elif args[0] == "export":
            dest = Path(args[args.index("--output-dir") + 1]) / f"{job}.apkg"
            dest.write_bytes(b"fixture")
            observe(f"artifact_path={dest}")
            observe("card_count=81" if action == "partial" else "card_count=100")
            if action == "partial":
                observe("export_status=partial")

    endpoint = "/studio-api/productions"
    payload = dict(id=str(uuid4()), name="DE", language="de", kind="highlights",
                   sourceExtension="txt", sourceText="Haus", highlightInput="vocabulary")
    service, client = setup_service(tmp_path, run)
    assert client.post(endpoint, json=payload).status_code == 202
    service.close()
    row = service.get(UUID(payload["id"]))
    assert row.status == "review" and not row.canDownload
    assert row.progress.review == 19 and "19" in row.message and len(calls) == 1
    assert row.progress.alternativesAccepted == 4 and row.progress.audioReduced
    service, client = setup_service(tmp_path, run)
    attempt = dict(id=str(uuid4()), action=action)
    assert client.post(f"{endpoint}/{row.id}/repair", json=attempt).status_code == 202
    service.close()
    assert service.get(row.id).canDownload
    assert all(job in args for args in calls[1:])
    if action == "repair":
        assert [args[0] for args in calls[1:]] == ["repair-text", "synthesize-audio", "export"]
        assert "--missing-only" in calls[2]
    else:
        assert len(calls) == 2 and "--allow-partial" in calls[-1]


@pytest.mark.parametrize("throttled", [True, False])
def test_highlight_audio_recovery_is_bounded_and_only_for_throttling(tmp_path, throttled):
    calls = []
    def run(args, observe):
        calls.append(args)
        if args[0] == "generate":
            observe(f"job_id={uuid4()}")
            observe("audio_processed_items=800")
            observe("failed_audio_items=38")
            if throttled:
                observe("throttled_audio_items=38")
        else:
            observe("audio_processed_items=38")
            observe("failed_audio_items=1")

    service, client = setup_service(tmp_path, run)
    payload = dict(id=str(uuid4()), name="DE", language="de", kind="highlights",
                   sourceExtension="txt", sourceText="Haus", highlightInput="vocabulary")
    assert client.post("/studio-api/productions", json=payload).status_code == 202
    service.close()
    result = service.get(UUID(payload["id"]))
    assert result.status == "failed" and not result.canDownload
    assert len(calls) == (2 if throttled else 1)
    if throttled:
        assert calls[1][-1] == "--missing-only"
        assert result.progress.failedAudio == 1


@pytest.mark.parametrize("action", ["partial", "audio", "export"])
@pytest.mark.parametrize(("language", "kind"), [("de", "highlights"), ("fr", "highlights"), ("es", "word-list")])
def test_resume_does_not_repeat_text(tmp_path, action, language, kind):
    job = str(uuid4())
    calls = []
    def run(args, observe):
        calls.append(args)
        if args[0] == "generate":
            observe(f"job_id={job}")
            raise ValueError("incomplete")
        if args[0] == "export":
            dest = Path(args[args.index("--output-dir") + 1]) / f"{job}.apkg"
            dest.write_bytes(b"fixture")
            observe(f"artifact_path={dest}")
            observe("card_count=2")
            if action == "partial":
                observe("export_status=partial")

    payload = dict(id=str(uuid4()), name="DE", language="de", kind="highlights",
                   sourceExtension="txt", sourceText="Haus", highlightInput="vocabulary")
    payload.update(language=language, kind=kind)
    if kind == "word-list":
        payload.pop("highlightInput")
        payload["supportLanguage"] = "pt"
    endpoint = "/studio-api/productions"
    service, client = setup_service(tmp_path, run)
    assert client.post(endpoint, json=payload).status_code == 202
    service.close()
    service, client = setup_service(tmp_path, run)
    attempt = dict(id=str(uuid4()), action=action)
    assert client.post(f"{endpoint}/{payload['id']}/repair", json=attempt).status_code == 202
    service.close()
    commands = [c[0] for c in calls]
    assert commands == (["generate", "synthesize-audio", "export"] if action == "audio" else ["generate", "export"])
    assert ("--allow-partial" in calls[-1]) == (action == "partial")
    result = service.get(UUID(payload["id"]))
    assert result.canDownload
    assert ("parcial" in result.stage) == (action == "partial")


def test_execution_settings_and_update_survive_restart(tmp_path, monkeypatch):
    calls = []
    first, second = str(uuid4()), str(uuid4())
    jobs = iter([first, second])

    def offline(self, args, observe, *, execution=None):
        calls.append((args, execution.environment() if execution else {}))
        if args[0] == "generate":
            job = next(jobs)
            observe(f"job_id={job}")
            if job == second:
                observe('studio_metrics={"requests":4,"priced":3,"cost":0.03}')
                raise RuntimeError("interrupted")
        elif args[0] == "export":
            job = args[args.index("--job-id") + 1]
            path = Path(args[args.index("--output-dir") + 1]) / f"{job}.apkg"
            path.write_bytes(b"fixture")
            observe(f"artifact_path={path}")
            observe("card_count=1")

    monkeypatch.setattr(ProductionService, "_cli", offline)
    endpoint = "/studio-api/productions"
    original = dict(id=str(uuid4()), name="DE", language="de", kind="highlights",
                    sourceExtension="txt", sourceText="Haus", highlightInput="vocabulary")
    options = dict(audioWorkers=2, overlapAudio=True, sentenceStrategy="on_repair")
    update = original | dict(id=str(uuid4()), updateFrom=original["id"], execution=options)
    for body in (original, update):
        service, client = setup_service(tmp_path, None)
        assert client.post(endpoint, json=body).status_code == 202
        service.close()
    service, client = setup_service(tmp_path, None)
    incompatible = original | dict(id=str(uuid4()), language="fr", updateFrom=original["id"])
    assert client.post(endpoint, json=incompatible).status_code == 409
    assert client.post(endpoint, json=original | {"execution": {"audioWorkers": 3}}).status_code == 422
    assert client.post(endpoint, json=incompatible | {"execution": options}).status_code == 422
    detail = endpoint + "/" + update["id"]
    assert client.post(detail + "/repair", json={"id": str(uuid4())}).status_code == 202
    service.close()
    assert client.get(detail).json()["execution"] == options
    assert client.get(detail).json()["priorCost"] == 0.03
    assert client.get(detail).json()["priorPriced"] == 3
    assert client.get(detail).json()["priorRequests"] == 4
    assert calls[0][1] == {}
    assert calls[2][1] == calls[3][1] == calls[4][1]
    assert calls[2][1]["MULTILANG_AUDIO_WORKERS"] == "2"
    assert calls[2][1]["MULTILANG_OVERLAP_AUDIO"] == "true"
    assert calls[2][1]["MULTILANG_HIGHLIGHT_DE_CANDIDATES"] == "on_repair"
    assert calls[-1][0][-2:] == ["--update-from-job", first]
    assert service.resolve_package(UUID(original["id"])).read_bytes() == b"fixture"
