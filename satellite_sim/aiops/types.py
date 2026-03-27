"""SatelliteAIOpsLab 核心数据类型"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Any


class AIOpsTaskLevel(IntEnum):
    DETECTION = 1     # 检测：卫星是否存在故障？
    LOCALIZATION = 2  # 定位：故障在哪个子系统？
    RCA = 3           # 根因分析：具体是什么故障？
    MITIGATION = 4    # 缓解：如何恢复正常？

    def label(self) -> str:
        return {1: "Detection", 2: "Localization", 3: "RCA", 4: "Mitigation"}[self.value]


@dataclass
class ExpectedSolution:
    """问题的预期答案（oracle）"""
    type: str       # binary | subsystem | fault_info | system_health
    answer: Any     # bool | str | dict{"fault_type":..,"severity":..} | str("NORMAL")
    top_k: int = 1  # Localization 时接受前 k 个答案


@dataclass
class ProblemDef:
    """AIOps 问题定义，对应 AIOpsLab 论文中的 P = ⟨T, C, S⟩"""
    id: str
    name: str
    task_level: AIOpsTaskLevel
    fault_id: str | None          # None = NOOP（无故障注入）
    description: str              # 呈现给 Agent 的问题描述（中文）
    solution: ExpectedSolution
    timeout_s: float = 300.0
    inject_delay_s: float = 8.0   # 注入故障后等待生效的秒数（真实时间）
    max_steps: int = 20


@dataclass
class AgentAction:
    """Agent 执行的单步动作记录"""
    step: int
    method: str
    params: dict
    result: Any
    timestamp: datetime
    duration_ms: float


@dataclass
class SessionState:
    """评测会话运行时状态"""
    problem_id: str
    agent_name: str
    start_time: datetime
    trajectory: list[AgentAction] = field(default_factory=list)
    submitted_solution: Any = None
    submitted_at: datetime | None = None
    completed: bool = False


@dataclass
class EvalResult:
    """单次评测结果，对应 AIOpsLab Table 3 / Table 4"""
    problem_id: str
    agent_name: str
    task_level: AIOpsTaskLevel
    success: bool
    score: float          # 0.0 ~ 1.0
    time_s: float         # 从会话开始到提交答案的时间
    steps: int            # Agent 执行的动作步数
    submitted_solution: Any
    expected_solution: Any
    trajectory: list[AgentAction]
    metrics: dict         # TTD/TTL/TTM、Acc@1、Acc@3 等

    def summary(self) -> str:
        status = "✓ PASS" if self.success else "✗ FAIL"
        return (
            f"[{status}] {self.problem_id} | "
            f"Level {self.task_level} ({self.task_level.label()}) | "
            f"Score={self.score:.2f} | Steps={self.steps} | Time={self.time_s:.1f}s"
        )
