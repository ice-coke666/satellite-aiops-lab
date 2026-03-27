"""问题池：从 YAML 加载并管理所有 AIOps 评测问题"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from satellite_sim.aiops.types import AIOpsTaskLevel, ExpectedSolution, ProblemDef


def _load_yaml(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _parse_problem(raw: dict) -> ProblemDef:
    sol_raw = raw["solution"]
    solution = ExpectedSolution(
        type=sol_raw["type"],
        answer=sol_raw["answer"],
        top_k=sol_raw.get("top_k", 1),
    )
    return ProblemDef(
        id=raw["id"],
        name=raw["name"],
        task_level=AIOpsTaskLevel(raw["task_level"]),
        fault_id=raw.get("fault_id"),
        description=raw["description"].strip(),
        solution=solution,
        timeout_s=float(raw.get("timeout_s", 300.0)),
        inject_delay_s=float(raw.get("inject_delay_s", 8.0)),
        max_steps=int(raw.get("max_steps", 20)),
    )


class ProblemPool:
    """问题注册表，对应 AIOpsLab Section 3.3"""

    def __init__(self, config_path: str | Path | None = None) -> None:
        if config_path is None:
            config_path = Path(__file__).parents[2] / "config" / "problem_pool.yaml"
        self._problems: dict[str, ProblemDef] = {}
        self._load(config_path)

    def _load(self, path: str | Path) -> None:
        data = _load_yaml(path)
        for raw in data.get("problems", []):
            p = _parse_problem(raw)
            self._problems[p.id] = p
        print(f"[ProblemPool] Loaded {len(self._problems)} problems from {path}")

    def get(self, problem_id: str) -> ProblemDef:
        if problem_id not in self._problems:
            raise KeyError(f"Problem '{problem_id}' not found. Available: {list(self._problems)}")
        return self._problems[problem_id]

    def list_all(self) -> list[ProblemDef]:
        return list(self._problems.values())

    def by_level(self, level: AIOpsTaskLevel) -> list[ProblemDef]:
        return [p for p in self._problems.values() if p.task_level == level]

    def summary(self) -> str:
        lines = ["Problem Pool Summary:", "-" * 50]
        for level in AIOpsTaskLevel:
            probs = self.by_level(level)
            lines.append(f"  Level {level} ({level.label()}): {len(probs)} problems")
            for p in probs:
                noop = " [NOOP]" if p.fault_id is None else ""
                lines.append(f"    - {p.id}{noop}")
        lines.append("-" * 50)
        lines.append(f"  Total: {len(self._problems)} problems")
        return "\n".join(lines)

    def to_dict(self) -> list[dict[str, Any]]:
        return [
            {
                "id": p.id,
                "name": p.name,
                "task_level": p.task_level,
                "task_label": p.task_level.label(),
                "fault_id": p.fault_id,
                "max_steps": p.max_steps,
                "timeout_s": p.timeout_s,
            }
            for p in self._problems.values()
        ]
