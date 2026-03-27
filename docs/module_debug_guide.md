# 模块调试指南

> 启动仿真服务后，所有调试均可在另一个终端中进行，无需重启主进程。

---

## 目录

1. [core — 基础类型与基础设施](#1-core--基础类型与基础设施)
2. [data — CSV 加载与重放引擎](#2-data--csv-加载与重放引擎)
3. [physics — 物理模型](#3-physics--物理模型)
4. [fault — 故障管理](#4-fault--故障管理)
5. [management — 仿真主循环](#5-management--仿真主循环)
6. [api — REST 接口层](#6-api--rest-接口层)
7. [aiops — AI 评测框架](#7-aiops--ai-评测框架)

---

## 1. `core` — 基础类型与基础设施

**文件**：`satellite_sim/core/`

| 文件 | 职责 |
|------|------|
| `types.py` | 所有数据类：`TelemetryFrame`、`FaultEvent`、`SatelliteState`、`Command`、`HealthAlert` |
| `clock.py` | 仿真时钟，支持加速、暂停、动态调速 |
| `event_bus.py` | 异步发布-订阅总线，8 个事件主题 |
| `state_store.py` | 线程安全的全局状态存储，带环形缓冲历史 |

### 调试方法

**检查时钟是否正常推进**
```python
from satellite_sim.core.clock import SimulationClock
from datetime import datetime, timezone

clk = SimulationClock()
clk.start(datetime.now(timezone.utc), speed=10.0)

import time
t0 = clk.now()
time.sleep(1)
t1 = clk.now()
# 真实 1 秒 → 仿真 10 秒
print((t1 - t0).total_seconds())   # 应输出 ~10.0
```

**监听事件总线**
```python
import asyncio
from satellite_sim.core.event_bus import get_event_bus

bus = get_event_bus()

def on_tick(payload):
    print(f"[tick] sim_time={payload}")

bus.subscribe("sim.tick", on_tick)

# 在已运行的仿真中，等待下一次 dispatch_all() 即可触发
```

**直接读取全局状态**
```python
from satellite_sim.core.state_store import get_state_store

store = get_state_store()
state = store.get_current()
if state:
    print(state.mode.value)                          # 当前卫星模式
    print(list(state.telemetry.keys()))              # 已加载数据包 ID
    print(len(state.active_faults))                  # 活跃故障数
```

**检查历史缓冲**
```python
frames = store.get_history("0x0826", last_n=5)
for f in frames:
    print(f.sim_time, f.fields.get("ZTMD214-母线电压"))
```

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| `state_store.get_current()` 返回 `None` | 仿真尚未完成第一个 tick | 检查 `main.py` 是否正常启动，CSV 是否加载成功 |
| 事件总线 handler 不触发 | `dispatch_all()` 未被调用 | 只有在仿真 tick 循环中才会分发，独立脚本需手动 `await bus.dispatch_all()` |
| `_to_python()` 返回 `None` | 遥测字段含 NaN/Inf | 正常行为，表示原始数据缺失 |

---

## 2. `data` — CSV 加载与重放引擎

**文件**：`satellite_sim/data/`

| 文件 | 职责 |
|------|------|
| `csv_loader.py` | 读取 16 个 CSV 文件，统一时间索引，处理 NaN |
| `replay_engine.py` | 按仿真时间插值（数值）或前向填充（字符串），支持循环回放 |

### 调试方法

**独立测试 CSV 加载**
```python
import yaml
from satellite_sim.data.csv_loader import CSVLoader

with open("config/simulation.yaml") as f:
    cfg = yaml.safe_load(f)

data_cfg = cfg["data"]
loader = CSVLoader(data_cfg["path"], data_cfg["packets"])
frames = loader.load_all()
# 输出每个包的行数，缺失文件会打印警告

print(loader.get_time_range())          # 各包公共时间范围
print(loader.loaded_packets())          # 成功加载的包 ID
```

**检查某个数据包的列名**
```python
df = loader.get_frame("0x0826")
print(df.columns.tolist())
print(df.head())
```

**测试重放引擎插值**
```python
from satellite_sim.data.replay_engine import ReplayEngine
from datetime import datetime, timezone

engine = ReplayEngine(frames, loop=True)

# 查询任意时刻的遥测
t = datetime(2024, 1, 1, 0, 5, 0, tzinfo=timezone.utc)
frame = engine.get_frame("0x0826", t)
print(frame.fields.get("ZTMD214-母线电压"))

# 连续两个时刻，值应线性插值
t1 = datetime(2024, 1, 1, 0, 5, 3, tzinfo=timezone.utc)
frame1 = engine.get_frame("0x0826", t1)
print(frame1.fields.get("ZTMD214-母线电压"))
```

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| `[CSVLoader] File not found` | 数据路径错误 | 检查 `config/simulation.yaml` 中 `data.path` |
| 字段值跳变不连续 | 字段类型为字符串，走前向填充 | `df[col].dtype` 确认类型 |
| 循环点附近数值突变 | 循环时首尾数据不连续 | 调整 CSV 数据范围或关闭 `loop=False` 定位 |
| `get_time_range()` 返回 `None` | 所有包加载失败 | 检查文件路径和编码（需 UTF-8-BOM） |

---

## 3. `physics` — 物理模型

**文件**：`satellite_sim/physics/`

| 文件 | 职责 |
|------|------|
| `power_model.py` | 日食检测、电池 SOC 动态、母线电压计算 |
| `attitude_model.py` | 四元数积分、飞轮力矩 |
| `thermal_model.py` | 多节点热网络 |

物理模型的输出以 `_physics_` 前缀写入遥测帧，不覆盖原始 CSV 字段。

### 调试方法

**单步测试电源模型**
```python
from satellite_sim.physics.power_model import PowerModel

cfg = {
    "orbit_period_s": 5700,
    "eclipse_fraction": 0.35,
    "battery_capacity_ah": 10.0,
    "bus_nominal_v": 29.7,
    "bus_min_v": 26.0,
}
pm = PowerModel(cfg)

# 模拟阳照区
result = pm.update(elapsed_s=0, replay_solar_current=3.0, replay_bus_current=1.8, dt_s=1.0)
print(result["_physics_in_eclipse"])    # 0.0（阳照）
print(result["_physics_soc"])          # SOC 小幅上升

# 模拟日食：elapsed_s 在日食区间内
eclipse_start_s = 5700 * (1 - 0.35)   # ~3705s
result = pm.update(elapsed_s=eclipse_start_s + 10, replay_solar_current=3.0, replay_bus_current=1.8, dt_s=1.0)
print(result["_physics_in_eclipse"])    # 1.0（日食）
print(result["_physics_solar_current_total"])  # 0.0（无太阳能）
```

**验证 SOC 边界**
```python
# 持续放电，SOC 应降到 0.05 下界后不再下降
for i in range(5000):
    r = pm.update(elapsed_s=eclipse_start_s + i, replay_solar_current=0, replay_bus_current=5.0, dt_s=1.0)
print(r["_physics_soc"])   # 应等于 0.05
```

**查看物理字段是否写入遥测帧**
```python
# 启动仿真后，0x0826 帧应包含 _physics_* 前缀字段
from satellite_sim.core.state_store import get_state_store
store = get_state_store()
state = store.get_current()
frame = state.telemetry.get("0x0826")
physics_fields = {k: v for k, v in frame.fields.items() if k.startswith("_physics_")}
print(physics_fields)
```

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| `_physics_bus_voltage` 一直等于 26.0 | SOC 跌到最低值 | 检查负载电流是否异常大 |
| 日食检测不触发 | `orbit_period_s` 配置错误 | 打印 `pm.is_eclipse(elapsed_s)` 逐步验证 |
| 物理字段不出现在 API 响应中 | 对应数据包不在已加载列表 | 确认 `0x0826` 在 CSV 加载成功 |

---

## 4. `fault` — 故障管理

**文件**：`satellite_sim/fault/`

| 文件 | 职责 |
|------|------|
| `fault_catalog.py` | 从 `config/fault_catalog.yaml` 加载故障定义 |
| `fault_injector.py` | 注入/移除故障，将 effects 应用到遥测帧 |
| `fault_log.py` | 持久化故障历史到 SQLite |

**支持的 effect 类型**：`set_value`、`multiply`、`add_offset`、`set_string`、`exponential_decay`、`linear_drift`、`increment`、`increment_random`

### 调试方法

**列出全部故障定义**
```python
from satellite_sim.fault.fault_catalog import FaultCatalog

catalog = FaultCatalog("config/fault_catalog.yaml")
for name, defn in catalog._catalog.items():
    print(name, "→", defn.get("subsystem"), defn.get("severity"))
```

**手动注入故障并观察效果**
```python
from satellite_sim.fault.fault_injector import FaultInjector
from satellite_sim.core.types import TelemetryFrame
from datetime import datetime, timezone

injector = FaultInjector(catalog)
t = datetime.now(timezone.utc)

event = injector.inject("solar_array_1_open_circuit", t)
print(event.fault_id, event.effects)

# 构造一个模拟帧，看效果是否正确施加
frame = TelemetryFrame(
    packet_id="0x0821",
    sim_time=t,
    fields={"ZTMS005-太阳电池阵1电压": 18.5, "ZTMS006-太阳电池阵1电流": 2.3},
)
injector.apply_to_frame(frame, dt_s=1.0)
print(frame.fields)   # 电压/电流应变为 0 或被 multiply 修改
```

**测试 linear_drift 累积效果**
```python
event2 = injector.inject("gyro_drift", t)
for i in range(10):
    injector.apply_to_frame(frame, dt_s=1.0)
    # 某字段应每秒漂移 rate_per_s 的量
    print(frame.fields.get("ZTMK021-陀螺X角速度"))
```

**通过 API 注入/移除故障（仿真运行时）**
```bash
# 注入故障
curl -X POST http://localhost:8000/api/faults/inject \
  -H "Content-Type: application/json" \
  -d '{"fault_type": "solar_array_1_open_circuit"}'

# 查看活跃故障，获取 fault_id
curl http://localhost:8000/api/faults/active

# 按 fault_id 移除
curl -X DELETE http://localhost:8000/api/faults/<fault_id>

# 清除所有故障
curl -X DELETE http://localhost:8000/api/faults/all
```

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| `inject()` 返回 `None` | 故障类型不在目录中 | 检查 YAML key 拼写，`catalog.get("xxx")` 测试 |
| 效果没有施加到遥测 | `field_pattern` 正则不匹配字段名 | `re.search(pattern, field_name)` 手动验证 |
| `linear_drift` 不累积 | `dt_s=0` 或 drift 状态字典未持久 | 确认 `FaultInjector` 实例复用，非每次新建 |
| 故障注入后仿真无变化 | 效果写在不同数据包上 | 检查 YAML 中 `field_pattern` 对应哪个包的字段 |

---

## 5. `management` — 仿真主循环

**文件**：`satellite_sim/management/`

| 文件 | 职责 |
|------|------|
| `satellite_manager.py` | 主循环，驱动每个 tick 的数据流转 |
| `health_monitor.py` | 基于阈值的健康告警，10 个监测点 |
| `mode_manager.py` | 卫星工作模式状态机（normal/safe/emergency/detumbling） |
| `autonomous_rules.py` | 自主规则引擎，自动响应告警和故障 |

**每个 tick 的执行顺序**：
```
处理命令队列 → 获取重放遥测 → 应用物理 → 注入故障 → 健康检查 → 模式评估 → 发布事件
```

### 调试方法

**打印每 tick 的关键数值**（临时在 `satellite_manager.py` 中加入）
```python
# 在 run() 循环的末尾加：
if int(elapsed_s) % 10 == 0:   # 每 10 仿真秒打印一次
    bus_v = self._get_field(all_frames, "0x0826", "ZTMD214-母线电压")
    print(f"[tick] t={elapsed_s:.0f}s mode={new_mode.value} bus={bus_v:.2f}V faults={len(active_faults)}")
```

**通过 API 实时观测状态**
```bash
# 卫星状态概览
curl http://localhost:8000/api/status

# 仿真信息（速度、已运行时间）
curl http://localhost:8000/api/simulation/info

# 调整仿真速度
curl -X POST http://localhost:8000/api/simulation/control \
  -H "Content-Type: application/json" \
  -d '{"action": "set_speed", "value": 1}'

# 暂停/恢复
curl -X POST http://localhost:8000/api/simulation/control \
  -d '{"action": "pause"}'
curl -X POST http://localhost:8000/api/simulation/control \
  -d '{"action": "resume"}'
```

**触发模式切换（测试 HealthMonitor → ModeManager 链路）**
```bash
# 注入母线欠压故障，观察是否切入安全模式
curl -X POST http://localhost:8000/api/faults/inject \
  -d '{"fault_type": "bus_undervoltage"}'

# 轮询模式
watch -n1 'curl -s http://localhost:8000/api/status | python -m json.tool'
```

**调试健康告警阈值**（`health_monitor.py:THRESHOLDS`）
```python
from satellite_sim.management.health_monitor import HealthMonitor, THRESHOLDS
from satellite_sim.core.types import SatelliteState, TelemetryFrame, SatelliteMode
from datetime import datetime, timezone

# 构造一个越限状态
t = datetime.now(timezone.utc)
frame = TelemetryFrame("0x0826", t, {"ZTMD214-母线电压": 25.5})  # 低于 26V 临界值
state = SatelliteState(t, SatelliteMode.NORMAL, {}, {"0x0826": frame}, [], 0)

monitor = HealthMonitor()
alerts = monitor.check(state)
for a in alerts:
    print(a.message, a.severity.name)   # 应输出 CRITICAL
```

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| 主循环 CPU 占用 100% | `tick_interval_s` 太小（<0.01） | 调整 `config/simulation.yaml` 中 `tick_interval_s` |
| 模式不切换 | `ModeManager.evaluate()` 阈值条件未满足 | 打印 `bus_v` 和 `len(active_faults)` |
| 命令队列堆积 | 仿真 tick 慢，命令处理来不及 | 减小 speed_factor 或检查 CSV 加载耗时 |
| 告警持续刷屏 | 字段持续越限 | 正常现象，检查是否预期故障，或修改阈值 |

---

## 6. `api` — REST 接口层

**文件**：`satellite_sim/api/`

| 文件 | 职责 |
|------|------|
| `app.py` | FastAPI 应用工厂，挂载路由和静态文件 |
| `routes.py` | 所有 REST 端点（遥测/故障/命令/仿真控制/AIOps） |
| `ws.py` | WebSocket 推送，订阅 `telemetry.updated` 事件 |

### 端点速查表

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/status` | 卫星状态概览 |
| GET | `/api/telemetry` | 所有包快照 |
| GET | `/api/telemetry/{packet_id}` | 单包实时遥测 |
| GET | `/api/telemetry/{packet_id}/history` | 历史帧（`?last_n=60`） |
| GET | `/api/telemetry/{packet_id}/field/{field}` | 单字段时间序列 |
| GET | `/api/faults/catalog` | 故障库列表 |
| GET | `/api/faults/active` | 当前活跃故障 |
| POST | `/api/faults/inject` | 注入故障 `{"fault_type": "..."}` |
| DELETE | `/api/faults/{fault_id}` | 移除单个故障 |
| DELETE | `/api/faults/all` | 清除所有故障 |
| POST | `/api/commands` | 下达指令 |
| POST | `/api/simulation/control` | 暂停/恢复/调速 |
| GET | `/api/aiops/problems` | 评测问题列表 |
| GET | `/api/aiops/sessions` | 历史评测结果 |

### 调试方法

**用 Python 脚本测试端点**
```python
import httpx

BASE = "http://localhost:8000/api"

# 查看电源数据包
r = httpx.get(f"{BASE}/telemetry/0x0826")
fields = r.json()["fields"]
print(fields.get("ZTMD214-母线电压"))

# 查看某字段历史趋势
r = httpx.get(f"{BASE}/telemetry/0x0826/field/ZTMD214-母线电压?last_n=20")
for point in r.json():
    print(point["time"], point["value"])
```

**WebSocket 实时订阅**
```python
import asyncio
import json
import websockets

async def watch():
    async with websockets.connect("ws://localhost:8000/ws") as ws:
        while True:
            msg = await ws.recv()
            data = json.loads(msg)
            print(data.get("mode"), data.get("elapsed_s"))

asyncio.run(watch())
```

**FastAPI 自带 Swagger UI**

访问 `http://localhost:8000/docs` 可直接在浏览器中测试所有端点，无需 curl。

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| `/api/telemetry/0x0826` 返回 404 | packet_id 大小写 | 路由会自动补 `0x` 前缀，但需精确包 ID |
| 遥测字段值为 `null` | 原始数据 NaN 或 Inf | 正常，表示该时刻数据缺失 |
| WebSocket 连接立即断开 | 仿真尚未启动 | 确认 `main.py` 完成初始化 |
| `/api/faults/inject` 返回 404 | 故障类型不在 catalog | 先调 `/api/faults/catalog` 获取合法类型 |

---

## 7. `aiops` — AI 评测框架

**文件**：`satellite_sim/aiops/`

| 文件 | 职责 |
|------|------|
| `types.py` | 评测数据类：`AIOpsTaskLevel`、`ProblemDef`、`EvalResult`、`SessionState` |
| `problem_pool.py` | 从 `config/problem_pool.yaml` 加载 20 个问题 |
| `model_config.py` | 从 `config/models.yaml` 加载模型配置（API key、base_url） |
| `interface.py` | Agent 标准接口，封装所有可调用工具 |
| `orchestrator.py` | 评测会话编排器：注入故障→驱动 Agent→评分→清理 |
| `evaluator.py` | 评分器，按任务级别对比预期答案 |
| `agents/react_agent.py` | ReAct 风格 Agent，调用 OpenAI 兼容 API |

### 调试方法

**列出所有评测问题**
```python
from satellite_sim.aiops.problem_pool import ProblemPool

pool = ProblemPool()
for p in pool.list_all():
    print(f"{p.id:30s} Level={p.task_level} fault={p.fault_id}")
```

**检查模型配置是否正确加载**
```python
from satellite_sim.aiops.model_config import ModelConfigLoader

loader = ModelConfigLoader()
cfg = loader.get("qwen-max")    # 或 "gpt-4", "deepseek-chat"
print(cfg.name, cfg.base_url)
print("API key set:", bool(cfg.api_key))
```

**单步测试 Agent（不启动完整评测）**
```python
import asyncio
from satellite_sim.aiops.agents.react_agent import ReActSatelliteAgent

agent = ReActSatelliteAgent(
    problem_desc="当前卫星电源系统存在疑似故障，请分析。",
    instructions="Level 1 Detection — 判断是否有故障，用 submit_solution(solution=true/false) 作答。",
    api_docs="",
    model="qwen-max",
)

async def test():
    # 注意：get_action 是 async 方法
    action = await agent.get_action('{"mode": "safe", "active_faults_count": 1}')
    print(action)   # 应返回 JSON {"method": "get_satellite_status", "params": {}}

asyncio.run(test())
```

**运行单题评测（命令行）**
```bash
# 确保仿真已运行
python main.py &

# 运行单题，输出详细日志
python run_eval.py --problem detect-solar-001 --model qwen-max

# 运行快速场景（4题）
python run_eval.py --scenario quick --model qwen-max

# 结果保存为 JSON
python run_eval.py --scenario full --model qwen-max --output results.json
```

**手动模拟完整评测流程**
```python
import asyncio
from satellite_sim.aiops.orchestrator import SatelliteAIOpsOrchestrator
from satellite_sim.aiops.agents.react_agent import ReActSatelliteAgent

async def run():
    orch = SatelliteAIOpsOrchestrator("http://localhost:8000")

    # 初始化问题（注入故障、等待生效）
    prob_desc, instructions, api_docs = await orch.init_problem("detect-solar-001")

    # 创建 Agent
    agent = ReActSatelliteAgent(prob_desc, instructions, api_docs, model="qwen-max")
    orch.register_agent(agent, name="qwen-max")

    # 运行评测
    result = await orch.start_session()
    print(result.summary())
    print("成功:", result.success, "分数:", result.score)
    print("步数:", result.steps, "耗时:", f"{result.time_s:.1f}s")

asyncio.run(run())
```

**查看历史评测结果**
```bash
curl http://localhost:8000/api/aiops/sessions | python -m json.tool
```

**调试评分逻辑**
```python
from satellite_sim.aiops.evaluator import SatelliteEvaluator
from satellite_sim.aiops.problem_pool import ProblemPool

pool = ProblemPool()
evaluator = SatelliteEvaluator()

problem = pool.get("rca-solar-001")
# 模拟正确答案
result = evaluator.evaluate(
    problem=problem,
    trajectory=[],
    submitted_solution={"fault_type": "solar_array_1_open_circuit", "severity": "critical"},
    total_time_s=15.0,
)
print(result.success, result.score)   # 应为 True, 1.0
```

**常见问题**

| 现象 | 原因 | 排查 |
|------|------|------|
| `KeyError: 'qwen-max'` | 模型未在 `models.yaml` 中定义 | `loader.list_models()` 查看可用名称 |
| Agent 一直调用 `get_satellite_status` | LLM 没有工具调用能力或 API 不支持 function calling | 换用支持 tool_call 的模型 |
| `init_problem` 超时 | 仿真服务未启动 | 先运行 `python main.py` |
| 评分始终为 0 | 答案格式不对（如 Detection 级别提交了字符串而非 bool） | 查看 `evaluator.py` 中对应级别的匹配逻辑 |
| `inject_delay_s` 期间无响应 | 正常等待故障生效 | 可在 `problem_pool.yaml` 中减小 `inject_delay_s` 加快调试 |
