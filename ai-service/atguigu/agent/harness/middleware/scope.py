from typing import Callable, Awaitable

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse

from atguigu.agent.harness.rules.skill import SKILL_CATALOG
from atguigu.agent.harness.run.context import AgentRunState, AgentRunContext
from atguigu.agent.llm.output import AgentOutput
from atguigu.common.settings import get_settings


class SkillScopeMiddleware(AgentMiddleware[AgentRunState, AgentRunContext, AgentOutput]):
    """
    对工具进行裁剪（根据领域）
    """

    async def awrap_model_call(
            self,
            request: ModelRequest[AgentRunContext],
            handler: Callable[[ModelRequest[AgentRunContext]], Awaitable[ModelResponse[AgentOutput]]],
    ) -> ModelResponse[AgentOutput]:
        """
        在llm调用之前，可以进行增强（也可以调用handler（llm）后进行处理）这里只进行调用前的增强
        根据领域码找该领域的工具
        """
        # 1. 获取领域码
        skill_code = request.state.get('skill_code')

        # 3. 根据配置决定工具可见范围
        #    static：微调模型训练/推理一致，始终暴露全部工具
        #    skill ：按领域裁剪，降低 API 小模型的工具混淆
        if get_settings().tool_scope_mode == "static":
            allowed_tools = list(request.tools)
        else:
            all_tool_name = ["load_skill"]
            if skill_code is not None:
                skill_definition = SKILL_CATALOG.get_skill_definition(skill_code)
                all_tool_name.extend(skill_definition.tools)
            allowed_tools = [tool for tool in request.tools if tool.name in all_tool_name]

        # 4.handler给模型工具
        return await handler(request.override(tools=allowed_tools, model_settings={"parallel_tool_calls": False}))
