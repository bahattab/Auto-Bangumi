"""The /posters route may only read files inside the poster directory."""

import pytest
from fastapi.responses import FileResponse

import main


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        ("a.jpg", True),
        # sibling directory with the same name prefix: a string prefix check would let
        # it pass
        ("../posters_x/secret.jpg", False),
        ("../secret.jpg", False),
    ],
)
def test_posters_rejects_paths_outside_base(tmp_path, monkeypatch, path, allowed):
    base = tmp_path / "posters"
    base.mkdir()
    monkeypatch.setattr(main, "_POSTERS_BASE", base)

    resp = main.posters(path)

    assert isinstance(resp, FileResponse) is allowed
    if not allowed:
        assert resp.status_code == 403
