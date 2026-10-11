"""Browsers revalidate every frontend file, so an update never mixes old and new ES modules."""

import pytest
from fastapi.testclient import TestClient

from app.server import app


@pytest.fixture(scope="module")
def client():
    """API client; static routes need no processed store."""
    return TestClient(app)


@pytest.mark.parametrize(
    "path", ["/", "/js/app.js", "/js/panels.js", "/css/app.css", "/readers/SkillCorner_Tracking_Viewer.html"]
)
def test_frontend_files_must_be_revalidated_before_reuse(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_an_unchanged_module_answers_304_and_keeps_the_header(client):
    etag = client.get("/js/panels.js").headers["etag"]
    response = client.get("/js/panels.js", headers={"If-None-Match": etag})
    assert response.status_code == 304
    assert response.headers["cache-control"] == "no-cache"
