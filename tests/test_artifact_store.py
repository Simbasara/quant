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
