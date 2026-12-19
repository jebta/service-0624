from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """AI Service 运行配置。"""

    ai_database_url: str = Field(
        ...,
        description="AI 服务 PostgreSQL 数据库连接地址",
    )
    api_host: str = Field("0.0.0.0", description="服务监听地址")
    api_port: int = Field(8002, description="服务监听端口")
    internal_service_token: str = Field(..., description="微服务内部调用共享令牌")
    jwt_secret: str = Field(..., description="JWT 签名密钥")
    jwt_algorithm: str = Field("HS256", description="JWT 签名算法")
    ecommerce_base_url: str = Field("http://192.168.200.166:8001/api/v1", description="电商业务服务接口地址")
    ecommerce_timeout_seconds: float = Field(8.0, description="调用电商业务服务的 HTTP 超时秒数")
    ecommerce_mode: Literal["live", "fixture"] = Field(
        "live",
        description="电商数据来源：live 调用线上服务，fixture 读取本地合成世界（用于离线评测）",
    )

    llm_provider: Literal["deepseek", "qwen"] = Field(
        "deepseek",
        description="大模型提供商类型",
    )
    llm_model: str = Field("deepseek-flash", description="大模型名称")
    llm_api_key: str = Field("", description="大模型 API Key")
    llm_base_url: str = Field("https://api.deepseek.com", description="大模型接口基础地址")
    llm_thinking_mode: Literal["True", "False"] = Field("False", description="是否开启大模型深度思考模式")
    llm_timeout_seconds: float = Field(30.0, description="调用大模型的超时秒数")
    agent_max_attempts: int = Field(2, description="Agent 推理与护栏校验最大尝试次数")

    history_message_limit: int = Field(30, description="注入上下文的最大历史消息条数")
    history_character_budget: int = Field(12000, description="注入上下文的最大历史字符预算")
    prompt_version: str = Field("customer-support-v2", description="当前系统提示词版本号")
    tool_scope_mode: Literal["skill", "static"] = Field(
        "skill",
        description="工具可见范围：skill 按领域裁剪，static 始终暴露全部工具（微调模型训练/推理一致时使用）",
    )

    typesafe_api_key: str = Field("", description="TypeSafe Jev 模型 API Key")
    typesafe_base_url: str = Field("https://api.typesafe.ai", description="TypeSafe Jev 接口基础地址")
    typesafe_model: str = Field("jev-latest", description="TypeSafe System One 决策模型名称")
    jev_enabled: bool = Field(True, description="是否启用 Jev 前置/后置校验")
    jev_handoff_enabled: bool = Field(
        True,
        description="是否启用 Jev 的转人工前置拦截；离线评测微调模型时置 False 以测量模型自身能力",
    )

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()