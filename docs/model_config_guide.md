# 模型配置使用指南

## 概述

SatelliteAIOpsLab 支持任意 OpenAI 兼容的 API，通过统一的配置文件管理不同的模型。

## 配置文件

模型配置位于 [config/models.yaml](../config/models.yaml)，格式如下：

```yaml
models:
  qwen-max:
    name: "Qwen Max"
    api_key: "${QWEN_API_KEY}"  # 从环境变量读取
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"
    model: "qwen-max"
    description: "通义千问最强模型"
```

## 环境变量配置

1. 复制 `.env.example` 为 `.env`
2. 填入真实的 API Key：

```bash
# 通义千问 API（阿里云）
QWEN_API_KEY=sk-your-qwen-api-key

# OpenAI API
OPENAI_API_KEY=sk-your-openai-api-key

# DeepSeek API
DEEPSEEK_API_KEY=sk-your-deepseek-api-key
```

## 使用方法

### 1. 查看可用模型

```bash
python run_eval.py --list-models
```

输出示例：
```
可用模型配置:
  qwen-max             - Qwen Max            (通义千问最强模型)
  qwen-plus            - Qwen Plus           (通义千问高性价比模型)
  qwen-turbo           - Qwen Turbo          (通义千问快速模型)
  gpt-4                - GPT-4               (OpenAI GPT-4)
  gpt-4-turbo          - GPT-4 Turbo         (OpenAI GPT-4 Turbo)
  deepseek-chat        - DeepSeek Chat       (DeepSeek 对话模型)
  ollama-llama3        - Llama 3 (Local)     (本地 Ollama Llama 3)
```

### 2. 使用指定模型运行评测

```bash
# 使用通义千问 Max
python run_eval.py --scenario quick --model qwen-max

# 使用 GPT-4
python run_eval.py --scenario quick --model gpt-4

# 使用 DeepSeek
python run_eval.py --scenario quick --model deepseek-chat

# 使用本地 Ollama
python run_eval.py --scenario quick --model ollama-llama3
```

### 3. 完整评测示例

```bash
# 快速测试（4题）- 使用 Qwen Plus
python run_eval.py --scenario quick --model qwen-plus --output results_qwen_plus.json

# 完整测试（20题）- 使用 GPT-4
python run_eval.py --scenario full --model gpt-4 --output results_gpt4.json

# 电源子系统专项 - 使用 DeepSeek
python run_eval.py --scenario power_subsystem --model deepseek-chat
```

## 添加新模型

### 方法 1: 修改配置文件

编辑 [config/models.yaml](../config/models.yaml)，添加新的模型配置：

```yaml
models:
  my-custom-model:
    name: "My Custom Model"
    api_key: "${MY_API_KEY}"
    base_url: "https://api.example.com/v1"
    model: "custom-model-name"
    description: "自定义模型描述"
```

然后在 `.env` 中添加对应的 API Key：

```bash
MY_API_KEY=sk-your-api-key
```

### 方法 2: 直接使用环境变量（兼容旧版本）

如果不想修改配置文件，可以直接在 `.env` 中配置：

```bash
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://api.example.com/v1
QWEN_MODEL=your-model-name
```

然后运行时不指定 `--model` 参数（会自动使用 .env 配置）。

## 支持的 API 提供商

### 通义千问（阿里云）

```yaml
qwen-max:
  api_key: "${QWEN_API_KEY}"
  base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"
  model: "qwen-max"
```

获取 API Key: https://dashscope.console.aliyun.com/

### OpenAI

```yaml
gpt-4:
  api_key: "${OPENAI_API_KEY}"
  base_url: "https://api.openai.com/v1"
  model: "gpt-4"
```

获取 API Key: https://platform.openai.com/api-keys

### DeepSeek

```yaml
deepseek-chat:
  api_key: "${DEEPSEEK_API_KEY}"
  base_url: "https://api.deepseek.com/v1"
  model: "deepseek-chat"
```

获取 API Key: https://platform.deepseek.com/

### 本地 Ollama

```yaml
ollama-llama3:
  api_key: "ollama"  # Ollama 不需要真实 API key
  base_url: "http://localhost:11434/v1"
  model: "llama3"
```

安装 Ollama: https://ollama.ai/

## 模型对比测试

可以使用不同模型运行相同场景，对比性能：

```bash
# 测试 Qwen Max
python run_eval.py --scenario quick --model qwen-max --output results_qwen_max.json

# 测试 GPT-4
python run_eval.py --scenario quick --model gpt-4 --output results_gpt4.json

# 测试 DeepSeek
python run_eval.py --scenario quick --model deepseek-chat --output results_deepseek.json
```

然后对比三个结果文件的指标（准确率、耗时、步数等）。

## 故障排查

### 1. 模型配置不存在

```
错误: 模型配置 'xxx' 不存在
```

解决：运行 `python run_eval.py --list-models` 查看可用配置。

### 2. API Key 未设置

```
ValueError: 环境变量 QWEN_API_KEY 未设置
```

解决：在 `.env` 文件中添加对应的 API Key。

### 3. API 连接失败

```
httpx.ConnectError: Connection refused
```

解决：
- 检查 `base_url` 是否正确
- 检查网络连接
- 如果使用本地模型（Ollama），确保服务已启动

### 4. 代理问题

如果遇到代理相关错误，检查 `httpx.AsyncClient` 是否设置了 `trust_env=False`。

## 最佳实践

1. **开发测试**: 使用 `qwen-turbo` 或 `gpt-3.5-turbo`（快速、便宜）
2. **正式评测**: 使用 `qwen-max` 或 `gpt-4`（性能最佳）
3. **本地调试**: 使用 `ollama-llama3`（无需 API Key，完全本地）
4. **批量对比**: 创建脚本循环测试多个模型，生成对比报告
