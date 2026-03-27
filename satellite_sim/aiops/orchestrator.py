"""SatelliteAIOps Orchestrator
对应 AIOpsLab Section 2.2 Orchestrator，管理评测会话生命周期
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from satellite_sim.aiops.evaluator import SatelliteEvaluator
from satellite_sim.aiops.interface import SatelliteInterface
from satellite_sim.aiops.problem_pool import ProblemPool
from satellite_sim.aiops.types import (
    AIOpsTaskLevel, EvalResult, ProblemDef, SessionState,
)

# 历史会话存储（内存，重启清空）
_SESSION_HISTORY: list[dict] = []


class SatelliteAIOpsOrchestrator:
    """
    卫星 AIOps 评测编排器。

    使用示例（仿 AIOpsLab Example 2.3）：
        orch = SatelliteAIOpsOrchestrator()
        prob_desc, instructions, api_docs = await orch.init_problem("detect-solar-001")
        agent = MyAgent(prob_desc, instructions, api_docs)
        orch.register_agent(agent, name="MyAgent")
        result = await orch.start_session()
        print(result.summary())
    """

    def __init__(self, base_url: str = "http://localhost:8000") -> None:
        self._base_url = base_url.rstrip("/")
        self.problem_pool = ProblemPool()
        self.evaluator = SatelliteEvaluator()
        self._current_problem: ProblemDef | None = None
        self._agent = None
        self._agent_name: str = "agent"
        self._interface: SatelliteInterface | None = None
        self._session: SessionState | None = None

    # ──────────────────────────────────────────────
    # 问题初始化（对应 AIOpsLab init_problem）
    # ──────────────────────────────────────────────

    async def init_problem(self, problem_id: str) -> tuple[str, str, str]:
        """
        初始化评测问题：
        1. 加载问题定义
        2. 注入故障（如有）并等待生效
        3. 返回 (problem_desc, instructions, api_docs) 给 Agent

        Returns:
            problem_desc: 问题背景描述
            instructions: 通用操作说明
            api_docs: ASI API 文档
        """
        problem = self.problem_pool.get(problem_id)
        self._current_problem = problem

        # 注入故障
        if problem.fault_id:
            await self._inject_fault(problem.fault_id)
            print(f"[Orchestrator] Fault '{problem.fault_id}' injected, waiting {problem.inject_delay_s}s...")
            await asyncio.sleep(problem.inject_delay_s)
        else:
            print(f"[Orchestrator] NOOP problem '{problem_id}': no fault injected.")

        # 创建新接口和会话
        if self._interface:
            await self._interface.close()
        self._interface = SatelliteInterface(self._base_url)
        self._session = SessionState(
            problem_id=problem_id,
            agent_name=self._agent_name,
            start_time=datetime.now(timezone.utc),
        )

        instructions = self._build_instructions(problem)
        api_docs = SatelliteInterface.get_api_docs()

        print(f"[Orchestrator] Problem '{problem_id}' ready. Level={problem.task_level.label()}, MaxSteps={problem.max_steps}")
        return problem.description, instructions, api_docs

    def _build_instructions(self, problem: ProblemDef) -> str:
        level = problem.task_level
        if level == AIOpsTaskLevel.DETECTION:
            submit_hint = 'submit_solution(solution=true) 或 submit_solution(solution=false)'
        elif level == AIOpsTaskLevel.LOCALIZATION:
            submit_hint = 'submit_solution(solution=["power", "adcs"]) — 按可能性从高到低排列子系统名称'
        elif level == AIOpsTaskLevel.RCA:
            submit_hint = 'submit_solution(solution={"fault_type": "xxx", "severity": "critical"})'
        else:
            submit_hint = 'send_command(...) 执行缓解操作，完成后 submit_solution(solution="已缓解")'

        return f"""
## 操作说明

**任务类型**: Level {level} — {level.label()}
**最大步数**: {problem.max_steps} 步
**超时时间**: {problem.timeout_s} 秒

## 工作流程建议

1. 首先调用 get_satellite_status() 获取卫星整体状态
2. 根据状态选择性查询相关子系统遥测数据
3. 分析数据，形成判断
4. 调用 submit_solution() 提交答案

## 提交格式

{submit_hint}

**注意**：每个问题只能提交一次答案，请在确认后再提交。
"""

    # ──────────────────────────────────────────────
    # Agent 注册
    # ──────────────────────────────────────────────

    def register_agent(self, agent: Any, name: str = "agent") -> None:
        self._agent = agent
        self._agent_name = name
        if self._session:
            self._session.agent_name = name
        print(f"[Orchestrator] Agent '{name}' registered.")

    # ──────────────────────────────────────────────
    # 评测主循环（对应 AIOpsLab start_problem）
    # ──────────────────────────────────────────────

    async def start_session(self, max_steps: int | None = None) -> EvalResult:
        if self._current_problem is None:
            raise RuntimeError("Call init_problem() first.")
        if self._agent is None:
            raise RuntimeError("Call register_agent() first.")

        problem = self._current_problem
        interface = self._interface
        session = self._session
        max_steps = max_steps or problem.max_steps

        start_time = time.monotonic()
        step = 0

        print(f"\n[Orchestrator] ▶ Session started: {problem.id}")
        print(f"{'─' * 60}")

        try:
            while step < max_steps:
                # 检查超时
                elapsed = time.monotonic() - start_time
                if elapsed > problem.timeout_s:
                    print(f"[Orchestrator] ⚠ Timeout after {elapsed:.1f}s")
                    break

                # 获取当前卫星状态（给 Agent 的观测）
                state_str = await self._get_state_str()

                # 请求 Agent 下一步动作
                print(f"\n[Step {step + 1}/{max_steps}] Requesting agent action...")
                try:
                    action_str = await self._agent.get_action(state_str)
                except Exception as e:
                    import traceback
                    print(f"[Orchestrator] Agent error: {e}")
                    traceback.print_exc()
                    break

                # 解析并执行动作
                method, params = self._parse_action(action_str)
                print(f"  → {method}({json.dumps(params, ensure_ascii=False)})")

                result = await interface.dispatch(method, params)
                step += 1

                # 检查是否已提交答案
                if interface.is_submitted():
                    print(f"  ✓ Solution submitted: {interface.get_submitted_solution()}")
                    break

        except asyncio.CancelledError:
            print("[Orchestrator] Session cancelled.")
        finally:
            await self._cleanup()

        total_time = time.monotonic() - start_time

        # 获取提交后的卫星状态（Mitigation 评估用）
        satellite_state = None
        if problem.task_level == AIOpsTaskLevel.MITIGATION:
            try:
                satellite_state = await self._get_raw_status()
            except Exception:
                pass

        result = self.evaluator.evaluate(
            problem=problem,
            trajectory=interface.get_trajectory(),
            submitted_solution=interface.get_submitted_solution(),
            total_time_s=total_time,
            satellite_state=satellite_state,
        )
        result.agent_name = self._agent_name

        # 记录到历史
        _SESSION_HISTORY.append(result_to_dict(result))

        print(f"\n{'─' * 60}")
        print(f"[Orchestrator] ■ {result.summary()}")
        print(f"{'─' * 60}\n")
        return result

    # ──────────────────────────────────────────────
    # 内部辅助
    # ──────────────────────────────────────────────

    async def _inject_fault(self, fault_id: str) -> None:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            resp = await client.post(
                f"{self._base_url}/api/faults/inject",
                json={"fault_type": fault_id},
            )
            resp.raise_for_status()

    async def _cleanup(self) -> None:
        """清理本次注入的故障，恢复仿真"""
        if self._current_problem and self._current_problem.fault_id:
            try:
                async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
                    active = await client.get(f"{self._base_url}/api/faults/active")
                    faults = active.json()
                    if not isinstance(faults, list):
                        faults = faults.get("faults", [])
                    fault_id = self._current_problem.fault_id
                    for f in faults:
                        if f.get("fault_type") == fault_id:
                            fid = f.get("fault_id")
                            await client.delete(f"{self._base_url}/api/faults/{fid}")
                            print(f"[Orchestrator] Cleaned up fault: {fid}")
            except Exception as e:
                print(f"[Orchestrator] Cleanup warning: {e}")

    async def _get_raw_status(self) -> dict:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            resp = await client.get(f"{self._base_url}/api/status")
            return resp.json()

    async def _get_state_str(self) -> str:
        try:
            status = await self._get_raw_status()
            # 简化状态，避免过大
            simplified = {
                "sim_time": status.get("sim_time"),
                "mode": status.get("mode"),
                "elapsed_s": status.get("elapsed_s"),
                "subsystem_status": status.get("subsystem_status", {}),
                "active_faults_count": len(status.get("active_faults", [])),
                "health_alerts_count": len(status.get("health_alerts", [])),
            }
            return json.dumps(simplified, ensure_ascii=False, default=str)
        except Exception as e:
            return json.dumps({"error": str(e)})

    @staticmethod
    def _parse_action(action_str: str) -> tuple[str, dict]:
        """解析 Agent 返回的动作字符串为 (method, params)"""
        if isinstance(action_str, dict):
            return action_str.get("method", "get_satellite_status"), action_str.get("params", {})
        try:
            action = json.loads(action_str)
            if isinstance(action, dict):
                return action.get("method", "get_satellite_status"), action.get("params", {})
        except (json.JSONDecodeError, TypeError):
            pass
        # 回退：把整个字符串作为方法名
        return action_str.strip(), {}

    def get_session_history(self) -> list[dict]:
        return list(_SESSION_HISTORY)


def result_to_dict(r: EvalResult) -> dict:
    return {
        "problem_id": r.problem_id,
        "agent_name": r.agent_name,
        "task_level": int(r.task_level),
        "task_label": r.task_level.label(),
        "success": r.success,
        "score": r.score,
        "time_s": r.time_s,
        "steps": r.steps,
        "submitted_solution": r.submitted_solution,
        "expected_solution": r.expected_solution,
        "metrics": r.metrics,
        "trajectory": [
            {
                "step": a.step,
                "method": a.method,
                "params": a.params,
                "duration_ms": round(a.duration_ms, 1),
                "timestamp": a.timestamp.isoformat(),
            }
            for a in r.trajectory
        ],
    }
