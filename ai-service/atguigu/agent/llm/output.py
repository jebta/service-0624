"""
 LLM的结构化输出对象
"""

from enum import StrEnum

from pydantic import BaseModel, Field

from atguigu.agent.harness.rules.action import ActionCode
from atguigu.app.models.enums import ReplyType


class Intent(StrEnum):
    """明确用户本轮业务诉求的意图枚举，可多选。"""

    ORDER = "order"  # 查询订单、状态、金额、明细、物流进度
    PRODUCT = "product"  # 商品、规格、库存、价格
    AFTER_SALES = "after_sales"  # 查询售后/退款进度
    REFUND = "refund"  # 申请退款、退货、换货
    MODIFY = "modify"  # 取消订单、修改地址、修改信息
    COMPLAINT = "complaint"  # 投诉、表达不满
    POLICY = "policy"  # 平台规则、退换货政策
    SMALLTALK = "smalltalk"  # 寒暄、与电商无关的话题


class Slots(BaseModel):
    """从用户消息中抽取的业务槽位，未提供的槽位保持 None。"""

    order_id: str | None = Field(default=None, description="订单编号，例如 ORDER_001")
    time: str | None = Field(default=None, description="用户提到的订单/售后时间，保留原话，例如「上周」「3 天前」")
    address: str | None = Field(default=None, description="用户提到的收货地址，保留原话")
    amount: str | None = Field(default=None, description="用户提到的金额，保留原话，例如「199」「两百块」")
    issue_type: str | None = Field(default=None,
                                  description="问题类型，例如：未收到货、质量问题、发错货、少件、商品与描述不符、不喜欢")


class Conflict(BaseModel):
    """同一槽位在对话中出现多个不一致取值时的冲突记录。"""

    field: str = Field(description="发生冲突的槽位名，例如 address")
    values: list[str] = Field(description="用户在不同轮次给出的全部冲突取值")


class PageAction(BaseModel):
    """定义 Agent 建议用户前往页面完成的操作。"""
    action_code: ActionCode = Field(description="服务端允许的页面动作编码")
    resource_id: str | None = Field(default=None,
                                    description="具体订单页面动作使用的订单编号，必须与订单详情工具成功确认的订单编号一致；订单列表页不提供")


class AgentOutput(BaseModel):
    """定义大语言模型必须返回的结构化结果"""
    intent: list[Intent] = Field(min_length=1,
                                  description="本轮用户诉求的业务意图，可多选，按主次排序；至少一项")
    slots: Slots = Field(default_factory=Slots,
                         description="从用户消息中抽取的槽位；未提供或不明确的槽位保持为空")
    conflicts: list[Conflict] = Field(default_factory=list,
                                      description="同一槽位出现多个不一致取值时记录，没有冲突时为空列表")
    reply_type: ReplyType = Field(description="本轮客服回复的业务类型")
    text: str = Field(description="可以直接展示给用户的完整回复内容")
    handoff_summary: str | None = Field(default=None,
                                        description="仅当 reply_type 为 REQUEST_HANDOFF 时提供面向人工客服的问题摘要")
    page_action: PageAction | None = Field(default=None,
                                           description="仅当用户要求取消订单、修改地址、申请售后或打开订单页面时提供；仅查询业务信息时不提供")
