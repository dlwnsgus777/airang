from pathlib import Path

import pytest

from airang import cli
from airang.config import Settings
from airang.scenario import load_scenario, run_scenarios

SCENARIO_FILES = sorted(Path("fixtures/scenarios").glob("*/scenario.toml"))


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=[it.parent.name for it in SCENARIO_FILES])
def test_저장한_시나리오는_키_없이_재생하면_모두_정답_라벨대로_나온다(tmp_path, path):
    settings = Settings(_env_file=None, AIRANG_MODE="replay", AIRANG_RUNS_DIR=tmp_path)
    def make_app(scenario, work, llm_dir):
        return cli.scenario_app(settings, scenario, work, llm_dir, real=False)

    outcomes = run_scenarios([load_scenario(path)], make_app, real=False, repeat=1, record=False,
                             work_root=tmp_path)

    failures = [failure for it in outcomes for step in it.steps for failure in step.failures]
    assert failures == []
