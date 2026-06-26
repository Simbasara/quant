import pytest

from quant_research.orchestration import ArtifactStore


def test_artifact_store_writes_and_reads_json_under_research_id(tmp_path):
    store = ArtifactStore(tmp_path)
    payload = {"status": "created", "research_id": "research-001"}

    store.write_json("research-001", "run_state", payload)

    artifact_path = tmp_path / "research-001" / "run_state.json"
    assert artifact_path.exists()
    assert store.read_json("research-001", "run_state") == payload


def test_artifact_path_returns_json_path_under_research_id(tmp_path):
    store = ArtifactStore(tmp_path)

    path = store.artifact_path("research-001", "run_state")

    assert path == tmp_path / "research-001" / "run_state.json"
    assert path.name == "run_state.json"


@pytest.mark.parametrize("research_id", ["../outside", "/tmp/run", "nested/run"])
def test_artifact_path_rejects_unsafe_research_id(tmp_path, research_id):
    store = ArtifactStore(tmp_path)

    with pytest.raises(ValueError):
        store.artifact_path(research_id, "run_state")


@pytest.mark.parametrize("artifact_name", ["../run_state", "/tmp/run_state", "nested/run_state"])
def test_artifact_path_rejects_unsafe_artifact_name(tmp_path, artifact_name):
    store = ArtifactStore(tmp_path)

    with pytest.raises(ValueError):
        store.artifact_path("research-001", artifact_name)
