import json

import pytest

RESEARCH_PROJECT = {
    "name": "Notebook Project",
    "short_name": "NBK",
    "goal": "Generate cloud notebooks.",
    "kind": "both",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


def test_colab_notebook_is_valid_and_contains_no_keys(client, project):
    secret = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "Colab key"},
    ).json()["secret"]

    response = client.get(f"/api/projects/{project['id']}/notebook?ticket=NBK-3&for=colab")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ipynb+json")
    raw = response.text
    assert secret not in raw
    assert "rb_" not in raw

    nb = json.loads(raw)
    assert nb["nbformat"] == 4
    assert len(nb["cells"]) >= 4
    joined = "\n".join("".join(cell["source"]) for cell in nb["cells"])
    assert "google.colab" in joined
    assert "userdata" in joined
    assert "NBK-3" in joined
    assert "localhost" in joined


def test_kaggle_notebook_is_valid_and_mentions_offline_file(client, project):
    response = client.get(f"/api/projects/{project['id']}/notebook?ticket=NBK-7&for=kaggle")
    assert response.status_code == 200, response.text
    nb = json.loads(response.text)
    assert nb["nbformat"] == 4
    joined = "\n".join("".join(cell["source"]) for cell in nb["cells"])
    assert "kaggle_secrets" in joined
    assert ".rbrun" in joined
    assert "NBK-7" in joined
    assert "rb_" not in joined


def test_invalid_platform_and_other_organization(client, stranger, project):
    assert client.get(f"/api/projects/{project['id']}/notebook?for=invalid").status_code == 422
    assert stranger.get(f"/api/projects/{project['id']}/notebook?for=colab").status_code == 404
