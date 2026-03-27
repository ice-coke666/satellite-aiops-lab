# 统一模型配置系统

## 功能概述

已实现统一的模型配置管理系统，支持任意 OpenAI 兼容的 API，方便测试不同的模型。

## 文件结构

```
satellite_sim/
├── config/
│   ├── models.yaml              # 模型配置文件（新增）
│   └── problem_pool.yaml        # 问题池配置
├── scenarios/                   # 测试场景配置（新增）
│   ├── README.md
│   ├── quick.yaml               # 快速测试（4题）
│   ├── full.yaml                # 完整测试（20题）
│   ├── power_subsystem.yaml     # 电源子系统专项
│   ├── detection_only.yaml      # Level 1 检测专项
│   └── advanced_only.yaml       # Level 3-4 高级任务
├── docs/
│   └── model_config_guide.md    # 模型配置使用指南（新增）
├── satellite_sim/aiops/
│   └── model_config.py          # 模型配置加载器（新增）
├── .env                         # API Key 配置（已更新）
├── .env.example                 # 配置模板（新增）
└── run_eval.py                  # 评测入口（已更新）
```

## 核心功能

### 1. 统一模型配置 (config/models.yaml)

支持的模型提供商：
- **通义千问**: qwen-max, qwen-plus, qwen-turbo
- **OpenAI**: gpt-4, gpt-4-turbo, gpt-3.5-turbo
- **DeepSeek**: deepseek-chat
- **本地 Ollama**: ollama-llama3

配置格式：
```yaml
models:
  qwen-max:
    name: "Qwen Max"
    api_key: "${QWEN_API_KEY}"  # 从环境变量读取
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"
    model: "qwen-max"
    description: "通义千问最强模型"
```

### 2. 灵活的测试场景 (scenarios/*.yaml)

预定义场景：
- **quick**: 快速测试（4题，每个 Level 各1题）
- **full**: 完整测试（全部20题）
- **power_subsystem**: 电源子系统专项
- **detection_only**: Level 1 检测专项（5题）
- **advanced_only**: Level 3-4 高级任务（10题）

场景格式：
```yaml
name: "快速测试"
description: "每个任务级别各选1个代表性问题"

problems:
  - detect-solar-001
  - localize-solar-001
  - rca-solar-001
  - mitigate-bus-001
```

### 3. 环境变量配置 (.env)

```bash
# 通义千问 API
QWEN_API_KEY=sk-your-qwen-api-key

# OpenAI API
OPENAI_API_KEY=sk-your-openai-api-key

# DeepSeek API
DEEPSEEK_API_KEY=sk-your-deepseek-api-key
```

## 使用方法

### 查看可用配置

```bash
# 列出所有问题
python run_eval.py --list

# 列出所有模型配置
python run_eval.py --list-models

# 列出所有场景（查看 scenarios/ 目录）
ls scenarios/
```

### 运行评测

```bash
# 使用场景 + 模型配置
python run_eval.py --scenario quick --model qwen-max

# 使用不同模型
python run_eval.py --scenario quick --model gpt-4
python run_eval.py --scenario quick --model deepseek-chat

# 保存结果
python run_eval.py --scenario full --model qwen-max --output results.json

# 单个问题测试
python run_eval.py --problem detect-solar-001 --model qwen-plus

# 按 Level 测试
python run_eval.py --level 1 --model qwen-turbo
```

### 模型对比测试

```bash
# 测试不同模型的性能
python run_eval.py --scenario quick --model qwen-max --output results_qwen.json
python run_eval.py --scenario quick --model gpt-4 --output results_gpt4.json
python run_eval.py --scenario quick --model deepseek-chat --output results_deepseek.json
```

## 添加自定义配置

### 添加新模型

编辑 `config/models.yaml`：

```yaml
models:
  my-model:
    name: "My Custom Model"
    api_key: "${MY_API_KEY}"
    base_url: "https://api.example.com/v1"
    model: "my-model-name"
    description: "自定义模型"
```

在 `.env` 中添加 API Key：

```bash
MY_API_KEY=sk-your-api-key
```

### 添加新场景

在 `scenarios/` 目录创建新的 `.yaml` 文件：

```yaml
name: "我的测试场景"
description: "自定义测试集"

problems:
  - detect-solar-001
  - rca-thermal-001
  - mitigate-bus-001
```

运行：

```bash
python run_eval.py --scenario my_test
```

## 兼容性

系统保持向后兼容：
- 如果模型配置文件不存在，自动回退到 `.env` 配置
- 旧的 `--model claude-opus-4-6` 参数仍然有效（会自动映射到 qwen-max）

## 测试脚本

```bash
# 测试模型配置加载
python test_model_config.py

# 测试场景加载
python test_scenario.py
```

## 详细文档

- [模型配置使用指南](docs/model_config_guide.md)
- [场景配置说明](scenarios/README.md)

## 优势

1. **统一管理**: 所有模型配置集中在一个文件
2. **灵活切换**: 一个参数即可切换不同模型
3. **环境隔离**: API Key 通过环境变量管理，不提交到 git
4. **易于扩展**: 添加新模型只需修改配置文件
5. **场景复用**: 预定义场景可快速测试不同模型
6. **对比测试**: 方便进行模型性能对比

## 示例工作流

```bash
# 1. 配置环境变量
cp .env.example .env
# 编辑 .env 填入真实 API Key

# 2. 查看可用配置
python run_eval.py --list-models
python run_eval.py --list

# 3. 快速测试
python run_eval.py --scenario quick --model qwen-max

# 4. 完整评测
python run_eval.py --scenario full --model qwen-max --output results_qwen.json

# 5. 对比不同模型
python run_eval.py --scenario quick --model gpt-4 --output results_gpt4.json
python run_eval.py --scenario quick --model deepseek-chat --output results_deepseek.json

# 6. 分析结果
# 对比 results_*.json 文件中的指标
```
