"""Exercise the built Studio with intercepted requests and an isolated Chromium profile."""

import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"


def main():
    jobs = [dict(id="old", jobId="job", status="completed", name="Musgrave",
                 updatedAt="2026-12-16T10:00:00Z", language="de", supportLanguage="de",
                 kind="highlights", highlightInput="vocabulary", canDownload=True)]
    submissions = []

    def route(request):
        path = urlsplit(request.request.url).path
        if path == "/studio-api/productions/catalog":
            return request.fulfill(json={"de": ["highlights"], "en": ["frequency"]})
        if path == "/studio-api/productions":
            if request.request.method == "POST":
                payload = request.request.post_data_json
                submissions.append(payload)
                progress = dict(total=1, processed=1, accepted=1, review=0, audio=None, pairs=0,
                                startedAt="2026-12-16T10:00:00Z", requests=4, priced=3, cost=0.013,
                                cache=0, hits=0, ram=None, tokens=23, repairs=0, blocked=0,
                                syntheses=0, failedAudio=0, textSeconds=2, exported=None, imported=1,
                                duplicates=0, excluded=0, perCard=2, reusedAudio=0)
                jobs.append(dict(jobs[0], id=payload["id"], status="running", canDownload=False,
                                 progress=progress, name="Teste", stage="Texto", message="Teste"))
                return request.fulfill(json=jobs[-1], status=202)
            return request.fulfill(json=jobs)
        if path == "/studio-api/sources/preview":
            return request.fulfill(json=dict(candidate_count=1, highlight_count=1, duplicates=0,
                                             ignored=0, excerpts=[], items=["Haus"], lexical_ready=1,
                                             lexical_distinct_forms=1, lexical_missing=0, lexical_incomplete=0))
        if path == "/" or path.startswith("/assets/"):
            return request.fulfill(path=DIST / (path.lstrip("/") or "index.html"))
        return request.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.route("**/*", route)
        page.goto("http://127.0.0.1:8956/#nova")

        def choose(label, option):
            page.locator("label").filter(has_text=label).locator(".select-trigger").first.click()
            page.get_by_role("option", name=re.compile("^" + option)).first.click()

        page.locator("input[maxlength='100']").fill("Teste")
        choose("Idioma estudado", "Alemão")
        choose("Tipo de material", "Destaques de leitura")
        choose("O que os destaques", "Palavras ou expressões")
        page.locator("input[type=file]").set_input_files(dict(name="lista.txt", mimeType="text/plain", buffer=b"Haus"))
        choose("Destino do pacote", "Atualizar")
        choose("Estratégia de frases", "Segunda candidata")
        choose("Geração dos áudios", "Palavra e frase")
        choose("Início da síntese", "A cada texto")
        page.get_by_role("button", name="Salvar rascunho").click()
        page.get_by_role("button", name="Editar rascunho").click()
        page.get_by_role("button", name="Gerar atualização").click()
        expect(page.get_by_text("Custo parcial do modelo")).to_be_visible()
        expect(page.get_by_text("75,0%")).to_be_visible()
        assert len(submissions) == 1
        assert submissions[0]["updateFrom"] == "old"
        assert submissions[0]["execution"] == dict(audioWorkers=2, overlapAudio=True, sentenceStrategy="on_repair")
        browser.close()
        print("Offline execution controls, saved draft, update and partial cost passed")


if __name__ == "__main__":
    main()
