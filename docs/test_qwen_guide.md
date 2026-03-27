# 测试 Qwen 模型 - 快速指南

## 前提条件

1. **启动卫星仿真服务器**
   ```bash
   cd f:\satellite_sim
   python -m satellite_sim.main
   ```
   服务器应该运行在 http://localhost:8000

2. **确认环境变量配置**
   检查 `.env` 文件中的 `QWEN_API_KEY` 是否已设置：
   ```bash
   QWEN_API_KEY=sk-af0bd19b890d465ea71ca754cf2a6658
   ```

## 测试方法

### 方法 1: 使用命令行（推荐）

打开新的命令行窗口，运行：

```bash
cd f:\satellite_sim

# 测试单个问题
python run_eval.py --problem detect-solar-001 --model qwen-max

# 快速测试（4个问题）
python run_eval.py --scenario quick --model qwen-max

# 完整测试（20个问题）
python run_eval.py --scenario full --model qwen-max --output results_qwen.json
```

### 方法 2: 使用测试脚本

直接双击运行：
- `test_qwen.bat` - 测试单个问题
- 或者在命令行运行 `python test_qwen.py`

### 方法 3: 测试不同的 Qwen 模型

```bash
# Qwen Max（最强，推荐用于正式评测）
python run_eval.py --scenario quick --model qwen-max

# Qwen Plus（高性价比）
python run_eval.py --scenario quick --model qwen-plus

# Qwen Turbo（快速，适合开发测试）
python run_eval.py --scenario quick --model qwen-turbo
```

## 可用的测试场景

```bash
# 查看所有可用场景
ls scenarios/

# 快速测试（4题，每个 Level 各1题）
--scenario quick

# 完整测试（全部20题）
--scenario full

# 电源子系统专项
--scenario power_subsystem

# Level 1 检测专项（5题）
--scenario detection_only

# Level 3-4 高级任务（10题）
--scenario advanced_only
```

## 查看可用配置

```bash
# 列出所有问题
python run_eval.py --list

# 列出所有模型配置
python run_eval.py --list-models
```

## 预期输出

成功运行后，你会看到类似的输出：

```
============================================================
  [1/4] detect-solar-001
============================================================
[ReActAgent] 使用模型配置: qwen-max (Qwen Max)
[Orchestrator] Problem: detect-solar-001 (Level 1: Detection)
[Orchestrator] Injecting fault: solar_panel_degradation

  ✓ Level 1 Detection: PASSED
  Steps: 6 | Time: 24.0s
  Metrics: {"accuracy": 1.0, "ttd": 24.0}

============================================================
  评测汇总 (Summary)
============================================================
  Level 1 (Detection  ): 1/1 passed (100%) | avg_steps=6.0 | avg_time=24.0s
────────────────────────────────────────────────────────────
  Overall: 1/1 passed (100%)
============================================================
```

## 故障排查

### 1. 服务器未启动
```
错误: Connection refused
解决: 先启动卫星仿真服务器
```

### 2. API Key 未设置
```
ValueError: 环境变量 QWEN_API_KEY 未设置
解决: 检查 .env 文件中的 QWEN_API_KEY
```

### 3. 模型配置不存在
```
KeyError: 模型配置 'xxx' 不存在
解决: 运行 python run_eval.py --list-models 查看可用配置
```

### 4. 代理问题
如果遇到网络连接问题，检查是否有代理设置干扰。

## 对比测试不同模型

```bash
# 测试 Qwen Max
python run_eval.py --scenario quick --model qwen-max --output results_qwen_max.json

# 测试 Qwen Plus
python run_eval.py --scenario quick --model qwen-plus --output results_qwen_plus.json

# 测试 Qwen Turbo
python run_eval.py --scenario quick --model qwen-turbo --output results_qwen_turbo.json

# 对比结果
# 查看三个 JSON 文件中的 metrics 字段
```

## 下一步

1. 先用 `--scenario quick` 快速测试，确认系统正常工作
2. 再用 `--scenario full` 进行完整评测
3. 保存结果到 JSON 文件，方便后续分析
4. 尝试不同的模型配置，对比性能

## 相关文档

- [模型配置使用指南](model_config_guide.md)
- [场景配置说明](../scenarios/README.md)
- [统一配置系统总览](unified_config_system.md)
