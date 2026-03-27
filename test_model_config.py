"""测试模型配置加载功能"""
import sys
from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent))

try:
    from satellite_sim.aiops.model_config import ModelConfigLoader

    print("=" * 60)
    print("测试模型配置加载")
    print("=" * 60)

    loader = ModelConfigLoader()
    print("\n✓ 配置文件加载成功")

    print("\n" + loader.summary())

    print("\n" + "=" * 60)
    print("测试获取单个配置")
    print("=" * 60)

    config = loader.get("qwen-max")
    print(f"\n配置名称: {config.name}")
    print(f"模型: {config.model}")
    print(f"Base URL: {config.base_url}")
    print(f"API Key: {config.api_key[:20]}..." if len(config.api_key) > 20 else f"API Key: {config.api_key}")
    print(f"描述: {config.description}")

    print("\n✓ 所有测试通过")

except Exception as e:
    print(f"\n✗ 错误: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
