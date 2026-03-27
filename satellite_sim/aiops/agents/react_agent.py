"""ReAct 风格卫星 AIOps Agent
使用 OpenAI 兼容 API 实现 Reasoning + Acting 循环
参考 AIOpsLab Section 3.1 中的 ReAct agent 设计
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from openai import OpenAI

from satellite_sim.aiops.agents.base import BaseAgent
from satellite_sim.aiops.model_config import ModelConfig, ModelConfigLoader


def _load_env() -> dict[str, str]:
    """从 .env 文件读取配置，环境变量优先"""
    env: dict[str, str] = {}
    env_path = Path(__file__).parents[3] / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    # 环境变量覆盖文件
    for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "QWEN_MODEL"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


# ASI 所有可用方法的 OpenAI tool schema
_ASI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_satellite_status",
            "description": "获取卫星整体状态：当前工作模式、各子系统健康状态、活跃故障数量等。建议作为第一步调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_telemetry",
            "description": "获取指定数据包的实时遥测数据。",
            "parameters": {
                "type": "object",
                "properties": {
                    "packet_id": {
                        "type": "string",
                        "description": (
                            "数据包ID：0x0821(电源), 0x0822(星务), 0x0823(热控), "
                            "0x0826(综合), 0x08A3(主测控), 0x08A5(备测控), "
                            "0x090D(姿控快速帧), 0x090E(姿控慢速帧), "
                            "0x09F5(GNSS), 0x0980(扩展板), 0x3030(整星健康)"
                        ),
                    }
                },
                "required": ["packet_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_telemetry_history",
            "description": "获取指定数据包最近 n 帧历史遥测，用于趋势分析。",
            "parameters": {
                "type": "object",
                "properties": {
                    "packet_id": {"type": "string", "description": "数据包ID"},
                    "n": {"type": "integer", "description": "历史帧数，默认20，最大100", "default": 20},
                },
                "required": ["packet_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_health_alerts",
            "description": "获取当前所有健康告警（传感器越限），包括子系统、字段、实测值、阈值和严重级别。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_active_faults",
            "description": "获取当前所有活跃故障列表，包括故障ID、类型、子系统和严重级别。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_fault_log",
            "description": "获取历史故障事件日志。",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "返回条数，默认20", "default": 20},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_subsystem_health",
            "description": "获取指定子系统的健康状态和关键遥测摘要。",
            "parameters": {
                "type": "object",
                "properties": {
                    "subsystem": {
                        "type": "string",
                        "description": "子系统名称：power | adcs | thermal | ttc | gnss | star_mgmt | extended_board",
                    }
                },
                "required": ["subsystem"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_command",
            "description": "向卫星发送遥控指令（仅 Mitigation 任务使用）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "指令类型：switch_mode | set_speed | pause | resume",
                    },
                    "params": {
                        "type": "object",
                        "description": 'switch_mode: {"value": "normal"|"safe"|"emergency"}, set_speed: {"value": 1~100}',
                        "default": {},
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_solution",
            "description": (
                "提交最终答案，触发评估。每个问题只能提交一次。\n"
                "- Detection: solution = true 或 false\n"
                "- Localization: solution = [\"power\", \"adcs\"] 按可能性排序\n"
                "- RCA: solution = {\"fault_type\": \"xxx\", \"severity\": \"critical\"}\n"
                "- Mitigation: solution = \"已切换到安全模式\""
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "solution": {"description": "最终答案（格式见描述）"},
                },
                "required": ["solution"],
            },
        },
    },
]

_SYSTEM_PROMPT = """你是一名专业的卫星健康管理 AI 工程师，具备丰富的航天器遥测分析和故障诊断经验。

你的工作是通过分析卫星遥测数据，完成指定的故障管理任务。

## 工作原则

1. **系统性分析**：先获取整体状态，再深入关键子系统
2. **证据驱动**：基于遥测数据的实际数值做判断，不要凭猜测
3. **高效决策**：步数有限，优先查询最相关的数据
4. **准确提交**：确认分析结论后再调用 submit_solution

## 子系统说明

- **power（电源）**: 太阳电池阵电流、母线电压/电流 → 数据包 0x0821, 0x0826
- **adcs（姿控）**: 角速度、飞轮转速、星敏 → 数据包 0x090D, 0x090E
- **thermal（热控）**: 温度传感器 → 数据包 0x0823
- **ttc（测控）**: 测控应答机状态 → 数据包 0x08A3, 0x08A5
- **gnss（导航）**: GNSS接收机状态 → 数据包 0x09F5
- **star_mgmt（星务）**: CAN总线、整星状态 → 数据包 0x0822
- **extended_board（扩展板）**: 热复位计数 → 数据包 0x0980

## 故障严重级别: fatal > critical > warning > info
"""


class ReActSatelliteAgent(BaseAgent):
    """ReAct 风格卫星 AIOps Agent，支持任意 OpenAI 兼容 API"""

    def __init__(
        self,
        problem_desc: str,
        instructions: str,
        api_docs: str,
        model: str = "qwen-max",
        model_config: ModelConfig | None = None,
    ) -> None:
        """
        Args:
            problem_desc: 问题描述
            instructions: 任务指令
            api_docs: API 文档
            model: 模型配置名称（从 config/models.yaml 加载）或直接的模型 ID
            model_config: 直接传入的模型配置（优先级高于 model 参数）
        """
        if model_config is None:
            # 尝试从配置文件加载
            try:
                loader = ModelConfigLoader()
                model_config = loader.get(model)
                print(f"[ReActAgent] 使用模型配置: {model} ({model_config.name})")
            except Exception as e:
                # 回退到旧的 .env 方式
                print(f"[ReActAgent] 无法加载模型配置 '{model}': {e}")
                print(f"[ReActAgent] 回退到 .env 配置")
                cfg = _load_env()
                api_key = cfg.get("OPENAI_API_KEY", "")
                base_url = cfg.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
                # 如果 model 参数是 claude-* 开头，自动换成 qwen 默认模型
                if model.startswith("claude"):
                    model = cfg.get("QWEN_MODEL", "qwen-max")
                model_config = ModelConfig(
                    name=model,
                    api_key=api_key,
                    base_url=base_url,
                    model=model,
                    description="从 .env 加载",
                )

        self.model = model_config.model
        self.client = OpenAI(api_key=model_config.api_key, base_url=model_config.base_url)
        self.messages: list[dict] = []
        self._init_messages(problem_desc, instructions)

    def _init_messages(self, problem_desc: str, instructions: str) -> None:
        self.messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"## 任务描述\n\n{problem_desc}\n\n"
                    f"{instructions}\n\n"
                    "请开始分析。首先获取卫星整体状态。"
                ),
            },
        ]

    async def get_action(self, state: str) -> str:
        """调用 Qwen API，获取下一步动作"""
        if len(self.messages) > 2:
            self.messages.append({
                "role": "user",
                "content": f"当前卫星状态：\n{state}\n\n请继续分析并决定下一步操作。",
            })

        response = self.client.chat.completions.create(
            model=self.model,
            messages=self.messages,
            tools=_ASI_TOOLS,
            tool_choice="auto",
            max_tokens=1024,
            extra_body={"enable_thinking": False},
        )

        msg = response.choices[0].message
        # 加入历史
        self.messages.append({"role": "assistant", "content": msg.content, "tool_calls": msg.tool_calls})

        # 解析 tool_call
        if msg.tool_calls:
            tc = msg.tool_calls[0]
            method = tc.function.name
            try:
                params = json.loads(tc.function.arguments)
            except Exception:
                params = {}

            # 将 tool result 占位加入历史
            self.messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": "（结果由系统处理）",
            })

            return json.dumps({"method": method, "params": params}, ensure_ascii=False)

        # 无 tool_call：从文本中提取答案或默认提交
        text = msg.content or ""
        return json.dumps({
            "method": "submit_solution",
            "params": {"solution": text[:500] if text else "分析完成"},
        }, ensure_ascii=False)

    def reset(self) -> None:
        self.messages = []
