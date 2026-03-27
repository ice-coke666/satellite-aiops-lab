"""SatelliteAIOpsLab 评测入口
用法：
  python run_eval.py --list                        # 列出所有问题
  python run_eval.py --problem detect-solar-001    # 运行单个问题
  python run_eval.py --level 1                     # 运行所有 Level 1 问题
  python run_eval.py --scenario quick              # 运行场景配置（scenarios/quick.yaml）
  python run_eval.py --all                         # 运行全部 20 个问题
  python run_eval.py --all --model claude-haiku-4-5-20251001  # 指定模型
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))

from satellite_sim.aiops import AIOpsTaskLevel, SatelliteAIOpsOrchestrator
from satellite_sim.aiops.agents.react_agent import ReActSatelliteAgent
from satellite_sim.aiops.model_config import ModelConfigLoader
from satellite_sim.aiops.orchestrator import result_to_dict
from satellite_sim.aiops.problem_pool import ProblemPool
from satellite_sim.aiops.types import EvalResult


def print_result(result: EvalResult) -> None:
    print(result.summary())
    print(f"  Metrics: {json.dumps(result.metrics, ensure_ascii=False, indent=4)}")


async def run_single(
    problem_id: str,
    base_url: str,
    model: str,
) -> EvalResult:
    orch = SatelliteAIOpsOrchestrator(base_url)

    prob_desc, instructions, api_docs = await orch.init_problem(problem_id)

    agent = ReActSatelliteAgent(prob_desc, instructions, api_docs, model=model)
    orch.register_agent(agent, name=f"ReActAgent({model})")

    result = await orch.start_session()
    print_result(result)
    return result


async def reset_simulation(base_url: str) -> None:
    """清理所有故障，恢复正常模式"""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            await client.delete(f"{base_url}/api/faults/all")
            await client.post(
                f"{base_url}/api/commands",
                json={"target_subsystem": "satellite", "action": "switch_mode",
                      "parameters": {"value": "normal"}, "issued_by": "run_eval"},
            )
        print("[run_eval] Simulation reset: all faults cleared, mode → normal")
    except Exception as e:
        print(f"[run_eval] Reset warning: {e}")


async def run_multiple(
    problem_ids: list[str],
    base_url: str,
    model: str,
) -> list[EvalResult]:
    # 评测开始前先重置
    await reset_simulation(base_url)

    results = []
    for i, pid in enumerate(problem_ids, 1):
        print(f"\n{'═' * 60}")
        print(f"  [{i}/{len(problem_ids)}] {pid}")
        print(f"{'═' * 60}")
        try:
            r = await run_single(pid, base_url, model)
            results.append(r)
        except Exception as e:
            print(f"  ✗ ERROR: {e}")
        # 每题结束后重置，确保下一题从干净状态开始
        await reset_simulation(base_url)
        await asyncio.sleep(2)

    return results


def print_summary(results: list[EvalResult]) -> None:
    if not results:
        return

    print(f"\n{'═' * 60}")
    print("  评测汇总 (Summary)")
    print(f"{'═' * 60}")

    by_level: dict[int, list[EvalResult]] = {}
    for r in results:
        by_level.setdefault(r.task_level, []).append(r)

    total_pass = sum(1 for r in results if r.success)
    total = len(results)

    for level in sorted(by_level):
        level_results = by_level[level]
        level_pass = sum(1 for r in level_results if r.success)
        label = AIOpsTaskLevel(level).label()
        acc = level_pass / len(level_results) * 100
        avg_steps = sum(r.steps for r in level_results) / len(level_results)
        avg_time = sum(r.time_s for r in level_results) / len(level_results)
        print(
            f"  Level {level} ({label:12s}): "
            f"{level_pass}/{len(level_results)} passed "
            f"({acc:.0f}%) | "
            f"avg_steps={avg_steps:.1f} | avg_time={avg_time:.1f}s"
        )

    overall_acc = total_pass / total * 100
    print(f"{'─' * 60}")
    print(f"  Overall: {total_pass}/{total} passed ({overall_acc:.0f}%)")
    print(f"{'═' * 60}\n")


def save_results(results: list[EvalResult], output: str) -> None:
    data = [result_to_dict(r) for r in results]
    with open(output, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    print(f"[run_eval] Results saved to {output}")


def load_scenario(scenario_name: str) -> list[str]:
    """从 scenarios/ 目录加载场景配置"""
    scenario_path = Path(__file__).parent / "scenarios" / f"{scenario_name}.yaml"
    if not scenario_path.exists():
        raise FileNotFoundError(f"场景配置不存在: {scenario_path}")

    with open(scenario_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    problem_ids = config.get("problems", [])
    if not problem_ids:
        raise ValueError(f"场景配置 {scenario_name} 中没有定义问题列表")

    print(f"[run_eval] 加载场景: {config.get('name', scenario_name)}")
    print(f"[run_eval] 描述: {config.get('description', 'N/A')}")
    return problem_ids


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SatelliteAIOpsLab 评测工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--problem", "-p", help="运行指定问题 ID")
    parser.add_argument("--level", "-l", type=int, choices=[1, 2, 3, 4], help="运行指定 Level 的所有问题")
    parser.add_argument("--scenario", "-s", help="运行场景配置（如 quick, full, power_subsystem）")
    parser.add_argument("--all", "-a", action="store_true", help="运行全部问题")
    parser.add_argument("--list", action="store_true", help="列出所有问题")
    parser.add_argument("--list-models", action="store_true", help="列出所有可用的模型配置")
    parser.add_argument("--model", "-m", default="qwen-max", help="模型配置名称（默认 qwen-max，见 config/models.yaml）")
    parser.add_argument("--base-url", default="http://localhost:8000", help="仿真系统 API 地址")
    parser.add_argument("--output", "-o", default="", help="结果输出文件（JSON），留空则不保存")

    args = parser.parse_args()
    pool = ProblemPool()

    if args.list:
        print(pool.summary())
        return

    if args.list_models:
        try:
            loader = ModelConfigLoader()
            print(loader.summary())
        except Exception as e:
            print(f"错误: {e}")
        return

    if args.problem:
        problem_ids = [args.problem]
    elif args.level:
        problem_ids = [p.id for p in pool.by_level(AIOpsTaskLevel(args.level))]
    elif args.scenario:
        problem_ids = load_scenario(args.scenario)
    elif args.all:
        problem_ids = [p.id for p in pool.list_all()]
    else:
        parser.print_help()
        print("\n提示：使用 --list 查看所有可用问题\n")
        return

    print(f"\n{'═' * 60}")
    print(f"  SatelliteAIOpsLab 评测")
    print(f"  模型: {args.model}")
    print(f"  问题数: {len(problem_ids)}")
    print(f"  仿真地址: {args.base_url}")
    print(f"{'═' * 60}")

    t0 = time.monotonic()
    results = asyncio.run(run_multiple(problem_ids, args.base_url, args.model))
    elapsed = time.monotonic() - t0

    print_summary(results)
    print(f"  总耗时: {elapsed:.1f}s")

    if args.output:
        save_results(results, args.output)


if __name__ == "__main__":
    main()
