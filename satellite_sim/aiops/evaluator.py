"""评估器：计算 Agent 提交答案的得分和各项指标
对应 AIOpsLab Section 2.2.3 Problem Evaluators
"""
from __future__ import annotations

from typing import Any

from satellite_sim.aiops.types import (
    AgentAction, AIOpsTaskLevel, EvalResult, ProblemDef,
)


class SatelliteEvaluator:
    """评估 Agent 在各 Task Level 的表现"""

    def evaluate(
        self,
        problem: ProblemDef,
        trajectory: list[AgentAction],
        submitted_solution: Any,
        total_time_s: float,
        satellite_state: dict | None = None,
    ) -> EvalResult:
        steps = len(trajectory)

        match problem.task_level:
            case AIOpsTaskLevel.DETECTION:
                success, score, metrics = self._eval_detection(
                    problem, submitted_solution, total_time_s
                )
            case AIOpsTaskLevel.LOCALIZATION:
                success, score, metrics = self._eval_localization(
                    problem, submitted_solution, total_time_s
                )
            case AIOpsTaskLevel.RCA:
                success, score, metrics = self._eval_rca(
                    problem, submitted_solution, total_time_s
                )
            case AIOpsTaskLevel.MITIGATION:
                success, score, metrics = self._eval_mitigation(
                    problem, submitted_solution, total_time_s, satellite_state, trajectory
                )
            case _:
                success, score, metrics = False, 0.0, {}

        # 通用指标
        metrics["steps"] = steps
        metrics["time_s"] = round(total_time_s, 2)
        metrics["submitted"] = submitted_solution is not None

        # 计算每类 API 调用次数
        api_usage: dict[str, int] = {}
        for action in trajectory:
            api_usage[action.method] = api_usage.get(action.method, 0) + 1
        metrics["api_usage"] = api_usage

        return EvalResult(
            problem_id=problem.id,
            agent_name="",  # 由 Orchestrator 填充
            task_level=problem.task_level,
            success=success,
            score=score,
            time_s=round(total_time_s, 2),
            steps=steps,
            submitted_solution=submitted_solution,
            expected_solution=problem.solution.answer,
            trajectory=trajectory,
            metrics=metrics,
        )

    # ──────────────────────────────────────────────
    # Level 1: Detection
    # ──────────────────────────────────────────────

    def _eval_detection(
        self, problem: ProblemDef, submitted: Any, time_s: float
    ) -> tuple[bool, float, dict]:
        expected = problem.solution.answer  # True or False
        if submitted is None:
            return False, 0.0, {"ttd_s": None, "reason": "no_submission"}

        # 规范化为 bool
        if isinstance(submitted, str):
            submitted_bool = submitted.lower() in ("true", "yes", "1", "是", "有")
        else:
            submitted_bool = bool(submitted)

        success = submitted_bool == expected
        score = 1.0 if success else 0.0
        return success, score, {
            "ttd_s": round(time_s, 2),  # Time-to-Detect
            "submitted_bool": submitted_bool,
            "expected_bool": expected,
        }

    # ──────────────────────────────────────────────
    # Level 2: Localization
    # ──────────────────────────────────────────────

    def _eval_localization(
        self, problem: ProblemDef, submitted: Any, time_s: float
    ) -> tuple[bool, float, dict]:
        expected = problem.solution.answer  # e.g. "power"
        top_k = problem.solution.top_k

        if submitted is None:
            return False, 0.0, {"ttl_s": None, "acc_at_1": False, "acc_at_k": False}

        # 规范化为列表
        if isinstance(submitted, str):
            candidates = [s.strip() for s in submitted.replace(",", " ").split()]
        elif isinstance(submitted, list):
            candidates = [str(s).strip() for s in submitted]
        else:
            candidates = [str(submitted)]

        acc_at_1 = len(candidates) > 0 and candidates[0] == expected
        acc_at_k = expected in candidates[:top_k]

        # 得分：Acc@1 满分，Acc@k 部分得分
        if acc_at_1:
            score = 1.0
        elif acc_at_k:
            score = 0.5
        else:
            score = 0.0

        return acc_at_k, score, {
            "ttl_s": round(time_s, 2),  # Time-to-Localize
            "acc_at_1": acc_at_1,
            f"acc_at_{top_k}": acc_at_k,
            "candidates": candidates,
            "expected": expected,
        }

    # ──────────────────────────────────────────────
    # Level 3: RCA
    # ──────────────────────────────────────────────

    def _eval_rca(
        self, problem: ProblemDef, submitted: Any, time_s: float
    ) -> tuple[bool, float, dict]:
        expected: dict = problem.solution.answer  # {"fault_type": ..., "severity": ...}

        if submitted is None:
            return False, 0.0, {"reason": "no_submission"}

        # 规范化：允许字符串 JSON
        if isinstance(submitted, str):
            import json
            try:
                submitted = json.loads(submitted)
            except Exception:
                return False, 0.0, {"reason": "invalid_json", "submitted": submitted}

        if not isinstance(submitted, dict):
            return False, 0.0, {"reason": "not_a_dict"}

        ft_match = submitted.get("fault_type", "").strip() == expected.get("fault_type", "")
        sev_match = submitted.get("severity", "").strip().lower() == expected.get("severity", "").lower()

        if ft_match and sev_match:
            score = 1.0
        elif ft_match:
            score = 0.6
        elif sev_match:
            score = 0.2
        else:
            score = 0.0

        success = ft_match and sev_match
        return success, score, {
            "fault_type_match": ft_match,
            "severity_match": sev_match,
            "submitted": submitted,
            "expected": expected,
            "time_s": round(time_s, 2),
        }

    # ──────────────────────────────────────────────
    # Level 4: Mitigation
    # ──────────────────────────────────────────────

    def _eval_mitigation(
        self,
        problem: ProblemDef,
        submitted: Any,
        time_s: float,
        satellite_state: dict | None,
        trajectory: list | None = None,
    ) -> tuple[bool, float, dict]:
        expected_mode = problem.solution.answer  # e.g. "SAFE"

        if satellite_state is None:
            return False, 0.0, {"reason": "no_satellite_state"}

        # Agent 必须实际执行了操作（send_command 或 submit_solution）
        agent_acted = trajectory is not None and any(
            a.method in ("send_command", "submit_solution") for a in trajectory
        )
        if not agent_acted:
            return False, 0.0, {
                "reason": "agent_took_no_action",
                "expected_mode": expected_mode.upper(),
                "actual_mode": satellite_state.get("mode", "").upper(),
            }

        actual_mode = satellite_state.get("mode", "").upper()
        expected_upper = expected_mode.upper()

        safe_hierarchy = ["NORMAL", "SAFE", "EMERGENCY", "DETUMBLING"]
        expected_idx = safe_hierarchy.index(expected_upper) if expected_upper in safe_hierarchy else 0
        actual_idx = safe_hierarchy.index(actual_mode) if actual_mode in safe_hierarchy else -1

        mode_ok = actual_idx >= expected_idx and actual_idx >= 0
        active_critical = satellite_state.get("active_faults_critical", 0)
        score = 1.0 if mode_ok else 0.0

        return mode_ok, score, {
            "ttm_s": round(time_s, 2),
            "expected_mode": expected_upper,
            "actual_mode": actual_mode,
            "mode_ok": mode_ok,
            "active_critical_faults": active_critical,
        }
