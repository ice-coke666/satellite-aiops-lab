# 测试场景配置

## 目录结构

```
scenarios/
├── README.md              # 本文档
├── quick.yaml             # 快速测试（4题）
├── full.yaml              # 完整测试（20题）
├── power_subsystem.yaml   # 电源子系统专项
├── detection_only.yaml    # Level 1 检测专项
└── advanced_only.yaml     # Level 3-4 高级任务
```

## 使用方法

### 1. 运行预定义场景

```bash
# 快速测试（4个问题，每个 Level 各1题）
python run_eval.py --scenario quick

# 完整测试（全部20个问题）
python run_eval.py --scenario full

# 电源子系统专项测试
python run_eval.py --scenario power_subsystem

# 仅测试故障检测能力（Level 1）
python run_eval.py --scenario detection_only

# 仅测试高级任务（Level 3-4）
python run_eval.py --scenario advanced_only
```

### 2. 保存结果

```bash
python run_eval.py --scenario quick --output results_quick.json
```

### 3. 指定模型

```bash
python run_eval.py --scenario quick --model claude-haiku-4-5-20251001
```

## 场景配置格式

每个场景是一个 YAML 文件，格式如下：

```yaml
name: "场景名称"
description: "场景描述"

problems:
  - detect-solar-001
  - localize-thermal-001
  - rca-bus-001
  - mitigate-comms-001
```

## 创建自定义场景

1. 在 `scenarios/` 目录创建新的 `.yaml` 文件
2. 按照上述格式定义场景
3. 使用 `--scenario <文件名>` 运行（不含 .yaml 后缀）

例如创建 `scenarios/my_test.yaml`：

```yaml
name: "我的测试场景"
description: "自定义测试集"

problems:
  - detect-solar-001
  - rca-thermal-001
```

运行：

```bash
python run_eval.py --scenario my_test
```

## 可用问题 ID

使用以下命令查看所有可用问题：

```bash
python run_eval.py --list
```

问题 ID 格式：`{task}-{subsystem}-{序号}`

- **task**: detect, localize, rca, mitigate
- **subsystem**: solar, thermal, bus, comms, adcs
- **序号**: 001, 002, ...
