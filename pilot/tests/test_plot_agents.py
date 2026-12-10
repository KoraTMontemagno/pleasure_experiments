"""plot_agents: simulated agents drawn with the monitor's overview figure."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from pleasure_experiments.pilot.synthetic_agent_participant_plots import (
    plot_agents,
)


class PlotAgentsTests(unittest.TestCase):
    def test_agents_cover_every_parameter_range(self):
        agents = plot_agents.make_agents(10, seed=1)
        self.assertEqual(len(agents), 10)
        for name, (low, high) in plot_agents.AGENT_RANGES.items():
            values = sorted(agent[name] for agent in agents)
            self.assertTrue(all(low <= v <= high for v in values))
            # stratified: one value in each tenth of the range
            for stratum, value in enumerate(values):
                self.assertLessEqual(value, low + (high - low) * (stratum + 1) / 10
                                     + 1e-3)

    def test_run_saves_overviews_group_figure_and_csv(self):
        config = {"habituation": 2, "pleasure_pipeline": {
            "annoyance_ntrials": 4, "pleasure_ntrials": 4,
            "minimum_intensity": 0.1, "maximum_intensity": 1.0,
            "automatic_mode": True, "validation_adjustment_step": 0.1,
            "final_trials_per_intensity": 2, "arousal_every_n_trials": 5}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "parameters.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            output = plot_agents.run(n_agents=2, seed=3,
                                     output=Path(folder) / "plots",
                                     config_path=path)
            self.assertTrue((output / "sim1_overview.png").is_file())
            self.assertTrue((output / "sim2_overview.png").is_file())
            self.assertTrue((output / "group_summary.png").is_file())
            with open(output / "agents.csv", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["agent"], "sim1")


if __name__ == "__main__":
    unittest.main()
