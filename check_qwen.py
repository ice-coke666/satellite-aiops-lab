"""简化的 Qwen 模型测试脚本 - 直接运行"""
import os
import sys
from pathlib import Path

# 设置路径
sys.path.insert(0, str(Path(__file__).parent))
os.chdir(Path(__file__).parent)

print("=" * 60)
print("Qwen 模型测试")
print("=" * 60)

# 1. 测试环境变量
print("\n[1/4] 检查环境变量...")
from dotenv import load_dotenv
load_dotenv()

qwen_key = os.getenv("QWEN_API_KEY")
if qwen_key:
    print(f"✓ QWEN_API_KEY: {qwen_key[:20]}...")
else:
    print("✗ QWEN_API_KEY 未设置")
    sys.exit(1)

# 2. 测试模型配置加载
print("\n[2/4] 加载模型配置...")
try:
    from satellite_sim.aiops.model_config import ModelConfigLoader
    loader = ModelConfigLoader()
    config = loader.get("qwen-max")
    print(f"✓ 模型配置加载成功: {config.name}")
    print(f"  - Model: {config.model}")
    print(f"  - Base URL: {config.base_url}")
except Exception as e:
    print(f"✗ 模型配置加载失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# 3. 测试 API 连接
print("\n[3/4] 测试 API 连接...")
try:
    from openai import OpenAI
    client = OpenAI(api_key=config.api_key, base_url=config.base_url)

    # 简单的 API 调用测试
    response = client.chat.completions.create(
        model=config.model,
        messages=[{"role": "user", "content": "你好"}],
        max_tokens=10
    )
    print(f"✓ API 连接成功")
    print(f"  - 响应: {response.choices[0].message.content}")
except Exception as e:
    print(f"✗ API 连接失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# 4. 运行完整评测
print("\n[4/4] 运行评测...")
print("请在命令行中运行以下命令:")
print("\n  python run_eval.py --problem detect-solar-001 --model qwen-max")
print("\n或者:")
print("\n  python run_eval.py --scenario quick --model qwen-max")

print("\n" + "=" * 60)
print("✓ 所有前置检查通过，可以开始评测")
print("=" * 60)
