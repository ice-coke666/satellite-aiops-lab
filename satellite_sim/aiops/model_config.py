"""模型配置加载器
支持从 YAML 配置文件加载不同的 API 配置
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# 尝试加载 .env 文件
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv 不是必需的


@dataclass
class ModelConfig:
    """模型配置"""
    name: str
    api_key: str
    base_url: str
    model: str
    description: str = ""

    def __post_init__(self):
        # 解析环境变量
        if self.api_key.startswith("${") and self.api_key.endswith("}"):
            env_var = self.api_key[2:-1]
            self.api_key = os.getenv(env_var, "")
            if not self.api_key:
                raise ValueError(f"环境变量 {env_var} 未设置")


class ModelConfigLoader:
    """模型配置加载器"""

    def __init__(self, config_path: str | Path | None = None):
        if config_path is None:
            # 默认路径：config/models.yaml
            config_path = Path(__file__).parent.parent.parent / "config" / "models.yaml"
        self.config_path = Path(config_path)
        self._configs: dict[str, ModelConfig] = {}
        self._load()

    def _load(self) -> None:
        """加载配置文件"""
        if not self.config_path.exists():
            raise FileNotFoundError(f"模型配置文件不存在: {self.config_path}")

        with open(self.config_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        models = data.get("models", {})
        for key, cfg in models.items():
            try:
                self._configs[key] = ModelConfig(
                    name=cfg.get("name", key),
                    api_key=cfg["api_key"],
                    base_url=cfg["base_url"],
                    model=cfg["model"],
                    description=cfg.get("description", ""),
                )
            except Exception as e:
                print(f"[ModelConfig] 跳过配置 {key}: {e}")

    def get(self, key: str) -> ModelConfig:
        """获取指定的模型配置"""
        if key not in self._configs:
            raise KeyError(f"模型配置 '{key}' 不存在，可用配置: {list(self._configs.keys())}")
        return self._configs[key]

    def list_all(self) -> list[str]:
        """列出所有可用的模型配置"""
        return list(self._configs.keys())

    def summary(self) -> str:
        """生成配置摘要"""
        lines = ["可用模型配置:"]
        for key, cfg in self._configs.items():
            lines.append(f"  {key:20s} - {cfg.name:20s} ({cfg.description})")
        return "\n".join(lines)
