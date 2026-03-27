"""测试场景加载功能"""
from pathlib import Path
import yaml

def load_scenario(scenario_name: str) -> list[str]:
    """从 scenarios/ 目录加载场景配置"""
    scenario_path = Path(__file__).parent / "scenarios" / f"{scenario_name}.yaml"
    print(f"查找场景文件: {scenario_path}")
    print(f"文件存在: {scenario_path.exists()}")

    if not scenario_path.exists():
        raise FileNotFoundError(f"场景配置不存在: {scenario_path}")

    with open(scenario_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    problem_ids = config.get("problems", [])
    if not problem_ids:
        raise ValueError(f"场景配置 {scenario_name} 中没有定义问题列表")

    print(f"\n场景名称: {config.get('name', scenario_name)}")
    print(f"描述: {config.get('description', 'N/A')}")
    print(f"问题列表: {problem_ids}")
    return problem_ids

if __name__ == "__main__":
    try:
        problems = load_scenario("quick")
        print(f"\n✓ 成功加载 {len(problems)} 个问题")
    except Exception as e:
        print(f"\n✗ 错误: {e}")
        import traceback
        traceback.print_exc()
