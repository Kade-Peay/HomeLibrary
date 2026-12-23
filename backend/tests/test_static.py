from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import NoCacheStaticFiles


def test_dev_frontend_files_are_not_cached(tmp_path):
    # With FRONTEND_DIR set, the dev server serves the pages; browsers must re-check them after code changes.
    (tmp_path / "main.js").write_text("console.log('hi')")
    app = FastAPI()
    app.mount("/", NoCacheStaticFiles(directory=tmp_path, html=True))
    r = TestClient(app).get("/main.js")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"
    assert "etag" in r.headers
