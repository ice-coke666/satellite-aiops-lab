"""直接测试 qwen 模型"""
import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

async def test_qwen():
    from satellite_sim.aiops import SatelliteAIOpsOrchestrator
    from satellite_sim.aiops.agents.react_agent import ReActSatelliteAgent

    print("=" * 60)
    print("测试 Qwen 模型")
    print("=" * 60)

    # 初始化
    orch = SatelliteAIOpsOrchestrator("http://localhost:8000")
    problem_id = "detect-solar-001"

    print(f"\n加载问题: {problem_id}")
    prob_desc, instructions, api_docs = await orch.init_problem(problem_id)

    print(f"\n创建 Agent (qwen-max)")
    agent = ReActSatelliteAgent(prob_desc, instructions, api_docs, model="qwen-max")
    orch.register_agent(agent, name="ReActAgent(qwen-max)")

    print(f"\n开始评测...")
    result = await orch.start_session()

    print("\n" + "=" * 60)
    print("评测结果")
    print("=" * 60)
    print(result.summary())
    print(f"\nMetrics: {result.metrics}")

    return result

if __name__ == "__main__":
    try:
        result = asyncio.run(test_qwen())
        print("\n✓ 测试完成")
    except Exception as e:
        print(f"\n✗ 错误: {e}")
        import traceback
        traceback.print_exc()
