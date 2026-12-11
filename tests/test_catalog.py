"""Exercise build-specific discovery, natural-language retrieval and the reference trust boundary."""

import pytest

from cytosim_mcp.catalog import discover, reference
from cytosim_mcp.native_reference import DIGEST, archive_path, install


@pytest.mark.parametrize("dimension", [2, 3])
def test_local_build_and_native_selectors(dimension):
    result = discover("MotorProp", category="python", dimension=dimension)
    assert result["build"]["compile_flags"]["DIM"] == dimension
    assert result["build"]["dimension"] == dimension
    assert "unloaded_speed" in result["items"][0]["members"]
    reports = discover("fiber:points", category="report", dimension=dimension)
    assert reports["items"][0]["name"] == "fiber:point"
    lattice = discover("fiber.lattice", category="parameter", dimension=dimension)["items"][0]
    assert "fiber_prop.cc:616" in lattice["activation_requires"]
    if result["build"]["compile_flags"]["FIBER_HAS_LATTICE"] == 0:
        assert "rejects enabling" in lattice["availability"]


def test_search_yields_native_geometry_and_attachment_syntax():
    from cytosim_mcp.native import NativeSpec

    tool = discover("prepare_native spec example", limit=1)["items"][0]
    assert tool["name"] == "prepare_native"
    spec = NativeSpec.model_validate(tool["example_arguments"]["spec"])
    assert spec.dimension == 2
    result = discover("prebound myosin crosslinkers", category="guide")
    entry = next(x for x in result["items"] if "Prebound" in x["name"])
    assert "attach1 = fiber1, A, center" in entry["syntax"]
    assert "attach2 = fiber2, B, center" in entry["syntax"]
    geometry = discover("antiparallel filament position", category="guide")
    assert any("position = X Y" in x["syntax"] for x in geometry["items"])
    assert discover("nucleator.branch_angle", category="parameter")["items"][0]["source"].endswith(
        ":54"
    )


def test_discovery_paging_and_categories():
    first = discover(category="command", limit=3)
    second = discover(category="command", offset=first["next_offset"], limit=3)
    assert first["total"] == second["total"]
    assert not {x["name"] for x in first["items"]} & {x["name"] for x in second["items"]}
    with pytest.raises(ValueError, match="category"):
        discover(category="invented")


@pytest.mark.skipif(
    not archive_path().is_file(), reason="Full upstream source is an optional install"
)
def test_read_and_search_exact_release_lines():
    path = "src/sim/hands/nucleator_prop.cc"
    single = reference(path=path, offset=53, limit=1)
    assert reference(path=f"{path}:54", limit=1) == single
    assert single["items"][0]["line"] == 54
    assert '"branch_angle"' in single["items"][0]["text"]
    assert single["source_sha256"] == DIGEST
    assert any(r["line"] == 54 for r in reference(path=path, query="branch_angle")["items"])
    global_hits = reference(query="someSite", limit=8)
    assert any(r["path"] == "src/sim/couple_set.cc" for r in global_hits["items"])
    paths = [item["path"] for item in reference(limit=20)["items"]]
    assert "LICENSE.txt" in paths
    with pytest.raises(ValueError, match="Unknown source path"):
        reference(path="../README.md")


def test_reference_requires_authentic_local_archive(tmp_path, monkeypatch):
    path = tmp_path / "altered.tar.gz"
    monkeypatch.setenv("CYTOSIM_REFERENCE_ARCHIVE", str(path))
    with pytest.raises(FileNotFoundError, match="install-reference"):
        reference()
    path.write_bytes(b"invalid source archive")
    with pytest.raises(ValueError, match="digest mismatch"):
        reference()
    with pytest.raises(ValueError, match="digest mismatch"):
        install()
