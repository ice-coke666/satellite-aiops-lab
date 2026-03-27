"""BaseAgent 抽象基类
所有 AIOps Agent 必须实现 get_action() 接口
对应 AIOpsLab Example 2.3 中的 Agent 接口设计
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class BaseAgent(ABC):
    """
    所有卫星 AIOps Agent 的基类。

    最简集成示例：
        class MyAgent(BaseAgent):
            def __init__(self, problem_desc, instructions, api_docs):
                self.context = problem_desc + instructions

            async def get_action(self, state: str) -> str:
                # 解析 state，决定下一步动作
                return '{"method": "get_satellite_status", "params": {}}'
    """

    @abstractmethod
    async def get_action(self, state: str) -> str:
        """
        根据当前卫星状态决定下一步动作。

        Args:
            state: 当前卫星状态的 JSON 字符串，包含模式、子系统健康、告警数等

        Returns:
            动作 JSON 字符串，格式：
            {"method": "<方法名>", "params": {<参数>}}

            可用方法见 SatelliteInterface.get_api_docs()

        示例：
            # 查询卫星状态
            '{"method": "get_satellite_status", "params": {}}'

            # 查询电源遥测
            '{"method": "get_telemetry", "params": {"packet_id": "0x0826"}}'

            # 提交检测答案
            '{"method": "submit_solution", "params": {"solution": true}}'

            # 提交定位答案
            '{"method": "submit_solution", "params": {"solution": ["power", "adcs"]}}'

            # 提交根因分析答案
            '{"method": "submit_solution", "params": {"solution": {"fault_type": "solar_array_1_failure", "severity": "critical"}}}'
        """

    def reset(self) -> None:
        """重置 Agent 内部状态（多问题评测时调用）"""
