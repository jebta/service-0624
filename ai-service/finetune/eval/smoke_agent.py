"""在进程内跑一轮真实 agent 的冒烟脚本。

用途：不启动 ai-service HTTP 服务，直接走 `AgentExecutor.start_run`，验证
schema、prompt、工具调用、validator 和数据库写入是否贯通。

前置条件：
1. 已用 uv 装好 Python 3.12 环境并安装 ai-service 依赖；
2. 电商服务（8001）、Postgres（5432）可达；
3. 环境变量覆盖数据库连接（sandbox 里 psycopg 必须加 sslmode=disable）。

示例：
    PYTHONPATH=. \
    AI_DATABASE_URL="${AI_DATABASE_URL:?Set AI_DATABASE_URL}" \
    python finetune/eval/smoke_agent.py "我上周买的鞋还没到，顺便退了吧"

注意：会在 agent_traces / agent_tool_calls 里写入真实记录，并消耗一次 LLM 调用额度。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import jwt

import atguigu.agent.harness.run.executor as executor_module
from atguigu.agent.agent import create_ai_agent
from atguigu.agent.harness.run.executor import AgentExecutor
from atguigu.app.schemas import AgentRunRequest, CurrentUser
from atguigu.common.settings import get_settings
from atguigu.infrastructure.db import async_session_factory


async def _skip_jev(messages):
    """冒烟时跳过 Jev 前置拦截，避免额外依赖和网络抖动。"""
    return False, None, 0, 0


async def run_once(message: str, user_id: str, conversation_id: str) -> dict:
    executor_module.check_input = _skip_jev

    settings = get_settings()
    access_token = jwt.encode(
        {"user_id": user_id, "role": "user"},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    current_user = CurrentUser(user_id=user_id, role="user", access_token=access_token)
    payload = AgentRunRequest(
        conversation_id=conversation_id,
        messages=[{"role": "user", "content": {"text": message}}],
        history=[],
    )

    agent = create_ai_agent()
    async with async_session_factory() as session:
        return await AgentExecutor(session, agent).start_run(payload, current_user)


def main() -> None:
    if sys.platform == "win32":
        # psycopg async 不支持 Windows 默认的 ProactorEventLoop
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    parser = argparse.ArgumentParser()
    parser.add_argument("message", help="用户这一轮说的话")
    parser.add_argument("--user-id", default="user_001")
    parser.add_argument("--conversation-id", default="conv-m0-smoke")
    args = parser.parse_args()

    result = asyncio.run(run_once(args.message, args.user_id, args.conversation_id))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
