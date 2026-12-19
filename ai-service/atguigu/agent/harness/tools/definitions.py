from typing import Annotated

from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langchain.tools import ToolRuntime
from langgraph.types import Command

from atguigu.agent.harness.rules.skill import SkillCode, SkillDefinition, SKILL_CATALOG
from atguigu.agent.harness.run.context import AgentRunContext
from atguigu.agent.harness.tools.executor import ToolExecutor, tool_executor
from atguigu.app.services.knowledge import search_kb
from atguigu.common.utils import normalized_resource_id
from atguigu.infrastructure.client import get_ecommerce_client


@tool  # 【声明第1步：注解】注册为 LangChain 标准工具
async def search_products(
        query: Annotated[str, "商品名称、类别、规格或用户描述的购买需求"],  # 【声明第2步：参数】指导模型填参 + 运行时
        runtime: ToolRuntime[AgentRunContext],
) -> str:
    """
    根据用户需求搜索当前在售商品。
    用户询问某类商品、商品名称，但没有明确商品编号时调用。
    返回匹配商品的名称、类别、价格、库存、状态、描述和规格。
    """
    # 1. 构建电商服务客户端
    ecommerce_client = get_ecommerce_client(runtime.context.access_token, runtime.context.user_id)

    # 2. 构建请求参数
    tool_arguments = {"query": query}
    # 3. 调用工具执行器，返回结果
    return await tool_executor.execute_tool(runtime, "search_products", tool_arguments,
                                      operator=lambda: ecommerce_client.get_json("/products",
                                                                                 query_params=tool_arguments))


@tool  # 【声明第1步：注解】注册为 LangChain 标准工具
async def get_product(
        product_id: Annotated[str, "用户明确提供商品编号或商品搜索结果返回的商品编号，例如 PRODUCT_001"],
        runtime: ToolRuntime[AgentRunContext],
) -> str:
    """
    查询一个商品的名称、价格、实时库存、销售状态、描述和规格。
    用户已经明确商品编号，并询问该商品的详情或库存信息时调用。
    """
    # 1. 构建电商服务客户端
    ecommerce_client = get_ecommerce_client(runtime.context.access_token, runtime.context.user_id)

    normalized_product_id = normalized_resource_id(product_id)
    # 2. 构建请求参数
    tool_arguments = {"product_id": normalized_product_id}
    # 3. 调用工具执行器，返回结果
    return await tool_executor.execute_tool(runtime, "get_product", tool_arguments,
                                      operator=lambda: ecommerce_client.get_json(f"/products/{normalized_product_id}"))


@tool  # 【声明第1步：注解】注册为 LangChain 标准工具
async def list_orders(
        runtime: ToolRuntime[AgentRunContext],
) -> str:
    """
    查询当前用户的订单列表。
    用户询问自己的订单但没有明确订单编号时调用。
    返回订单编号、状态、金额、创建时间和商品信息，只读取数据，不取消订单、退款或修改地址。
    """
    # 1. 构建电商服务客户端
    ecommerce_client = get_ecommerce_client(runtime.context.access_token, runtime.context.user_id)

    # 3. 调用工具执行器，返回结果
    return await tool_executor.execute_tool(runtime, "list_orders", {}, operator=lambda: ecommerce_client.get_json("/orders"))


@tool  # 【声明第1步：注解】注册为 LangChain 标准工具
async def get_order(
        order_id: Annotated[str, "用户明确提供或订单列表返回的订单编号，例如 ORDER_001"],  # 【声明第2步：参数】指导模型填参 + 运行时
        runtime: ToolRuntime[AgentRunContext],
) -> str:
    """
    查询当前用户的一条订单详情。
    用户已经明确订单编号，并询问该订单的状态、金额、创建时间或商品信息时调用。
    只读取数据，不取消订单、退款或修改地址。
    """
    # 1. 构建电商服务客户端
    ecommerce_client = get_ecommerce_client(runtime.context.access_token, runtime.context.user_id)

    normalized_order_id = normalized_resource_id(order_id)
    # 2. 构建请求参数
    tool_arguments = {"order_id": normalized_order_id}
    # 3. 调用工具执行器，返回结果
    return await tool_executor.execute_tool(runtime, "get_order", tool_arguments,
                                      operator=lambda: ecommerce_client.get_json(f"/orders/{normalized_order_id}",
                                                                                 query_params=tool_arguments))


@tool  # 【声明第1步：注解】注册为 LangChain 标准工具
async def get_logistics(
        order_id: Annotated[str, "用户明确提供订单编号或订单列表返回的订单编号，例如 ORDER_001"],
        runtime: ToolRuntime[AgentRunContext],
) -> str:
    """
    查询一个订单的物流公司、运单号、状态和物流轨迹。
    用户已经明确订单编号，并询问该订单的配送进度或物流信息时调用。
    订单基础信息应使用 get_order 查询
    """
    # 1. 构建电商服务客户端
    ecommerce_client = get_ecommerce_client(runtime.context.access_token, runtime.context.user_id)

    normalized_order_id = normalized_resource_id(order_id)

    # 2. 构建请求参数
    tool_arguments = {"order_id": normalized_order_id}

    # 3. 调用工具执行器，返回结果
    return await tool_executor.execute_tool(
        runtime,
        "get_logistics",
        tool_arguments,
        operator=lambda: ecommerce_client.get_json(f"/orders/{normalized_order_id}/logistics"))


@tool  # 【声明第1步：注解】注册为 LangChain 标准工具
async def list_after_sales(
        runtime: ToolRuntime[AgentRunContext],
        order_id: Annotated[str | None, "可选的订单编号；提供后只查询该订单的售后记录"] = None
) -> str:
    """
   查询当前用户的售后申请记录。
   用户询问退款、退货或换货申请的处理进度时调用。
   已经明确订单编号时按订单查询，否则返回当前用户的全部售后记录。
   """
    # 1. 构建电商服务客户端
    ecommerce_client = get_ecommerce_client(runtime.context.access_token, runtime.context.user_id)

    normalized_order_id = normalized_resource_id(order_id) if order_id is not None else None
    # 2. 构建请求参数
    tool_arguments = {"order_id": normalized_order_id} if normalized_order_id is not None else None
    # 3. 调用工具执行器，返回结果
    return await tool_executor.execute_tool(runtime, "list_after_sales", tool_arguments,
                                      operator=lambda: ecommerce_client.get_json("/after-sales",
                                                                                 query_params=tool_arguments))


@tool
async def load_skill(
        runtime: ToolRuntime[AgentRunContext],
        skill_code: Annotated[str, "用户当前问题最相关的客服领域技能码"]
):
    """
    加载客服领域技能并更新当前 Agent 的能力范围
    """
    # 1.根据code码得到skill_definition（兼容省略 _service 后缀的写法）
    raw_code = skill_code.strip()
    skill_definition: SkillDefinition | None = SKILL_CATALOG.get_skill_definition(raw_code)
    if skill_definition is None and not raw_code.endswith("_service"):
        skill_definition = SKILL_CATALOG.get_skill_definition(f"{raw_code}_service")
    if skill_definition is None:
        valid_codes = "、".join(code.value for code in SkillCode)
        return ToolMessage(
            content=f"未知领域码{skill_code}，可用领域码：{valid_codes}",
            tool_call_id=runtime.tool_call_id,
        )

    # 2.获得该领域的所有指导信息
    skill_guidance = "\n".join(
        f"{index}.{guidance}" for index, guidance in enumerate(skill_definition.guidance, start=1))

    # 3.利用Command修改state并返回工具消息
    return Command(
        update={
            "skill_code": skill_definition.code.value,
            "messages": [
                ToolMessage(content=f"已加载到领域码{skill_definition.code.value},且对应的领域指导是{skill_guidance}",
                            tool_call_id=runtime.tool_call_id)
            ]
        }
    )

@tool
async def search_knowledge(
        query: Annotated[str, "需要查询的平台规则、服务政策或帮助说明"],
        runtime: ToolRuntime[AgentRunContext]
) -> str:
    """
    查询平台知识内容。
    用户询问售后规则、服务政策时调用。
    该工具不用于查询订单、商品、库存、物流进度等实时业务数据。
    """
    return await tool_executor.execute_tool(
        runtime=runtime,
        tool_name="search_knowledge",
        arguments={"query": query},
        operator=lambda: search_kb()
    )