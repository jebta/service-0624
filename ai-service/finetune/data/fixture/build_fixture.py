"""构建确定性的「合成世界」fixture。

用法（在 ai-service 目录下）：
    python finetune/data/fixture/build_fixture.py

固定 seed=42，重复执行结果完全一致。生成的数据既用于训练轨迹模拟，也用于离线评测，
保证「同一订单在列表、详情、物流、售后里看到的信息」彼此自洽。
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIXTURE_DIR = Path(__file__).resolve().parent
SEED = 42
TZ = timezone(timedelta(hours=8))

# (product_id, name, category, price, status)
PRODUCTS: list[tuple[str, str, str, float, str]] = [
    ("PRODUCT_001", "轻量跑步鞋", "运动鞋服", 599.0, "ON_SALE"),
    ("PRODUCT_002", "透气运动T恤", "运动鞋服", 129.0, "ON_SALE"),
    ("PRODUCT_003", "降噪蓝牙耳机", "数码配件", 899.0, "ON_SALE"),
    ("PRODUCT_004", "无线充电器", "数码配件", 149.0, "ON_SALE"),
    ("PRODUCT_005", "不锈钢保温杯", "生活用品", 199.0, "ON_SALE"),
    ("PRODUCT_006", "陶瓷马克杯", "生活用品", 39.0, "ON_SALE"),
    ("PRODUCT_007", "机械键盘", "数码配件", 459.0, "ON_SALE"),
    ("PRODUCT_008", "人体工学鼠标", "数码配件", 239.0, "ON_SALE"),
    ("PRODUCT_009", "双肩通勤包", "箱包", 329.0, "ON_SALE"),
    ("PRODUCT_010", "旅行拉杆箱", "箱包", 699.0, "ON_SALE"),
    ("PRODUCT_011", "纯棉四件套", "家纺", 499.0, "ON_SALE"),
    ("PRODUCT_012", "记忆棉枕头", "家纺", 169.0, "ON_SALE"),
    ("PRODUCT_013", "空气炸锅", "厨房电器", 399.0, "ON_SALE"),
    ("PRODUCT_014", "电热水壶", "厨房电器", 159.0, "ON_SALE"),
    ("PRODUCT_015", "人体工学椅", "家具", 1299.0, "ON_SALE"),
    ("PRODUCT_016", "折叠书桌", "家具", 599.0, "OFF_SALE"),
    ("PRODUCT_017", "瑜伽垫", "运动鞋服", 89.0, "ON_SALE"),
    ("PRODUCT_018", "哑铃套装", "运动鞋服", 299.0, "ON_SALE"),
    ("PRODUCT_019", "护肤保湿套装", "美妆个护", 359.0, "ON_SALE"),
    ("PRODUCT_020", "电动牙刷", "美妆个护", 249.0, "ON_SALE"),
    ("PRODUCT_021", "儿童绘本套装", "图书", 199.0, "ON_SALE"),
    ("PRODUCT_022", "科幻小说三部曲", "图书", 129.0, "ON_SALE"),
    ("PRODUCT_023", "宠物自动喂食器", "生活用品", 459.0, "ON_SALE"),
    ("PRODUCT_024", "猫砂盆", "生活用品", 89.0, "ON_SALE"),
    ("PRODUCT_025", "桌面护眼台灯", "家居", 189.0, "ON_SALE"),
    ("PRODUCT_026", "香薰蜡烛", "家居", 99.0, "ON_SALE"),
    ("PRODUCT_027", "便携蓝牙音箱", "数码配件", 349.0, "ON_SALE"),
    ("PRODUCT_028", "手机支架", "数码配件", 59.0, "ON_SALE"),
    ("PRODUCT_029", "经典帆布鞋", "运动鞋服", 219.0, "ON_SALE"),
    ("PRODUCT_030", "羊毛围巾", "服饰", 159.0, "ON_SALE"),
]

USER_NAMES = [
    "王小明", "李思思", "张伟", "刘洋", "陈静", "杨帆", "赵磊", "黄敏",
    "周杰", "吴倩", "徐强", "孙丽", "马超", "朱婷", "胡军", "郭雪",
    "何平", "高远", "林晓", "罗琳",
]

CITIES = [
    ("北京市", "朝阳区建国路88号"),
    ("上海市", "浦东新区张江路100号"),
    ("杭州市", "西湖区文三路200号"),
    ("成都市", "武侯区天府大道300号"),
    ("广州市", "天河区体育西路400号"),
]

CARRIERS = [("顺丰速运", "SF"), ("中通快递", "ZT"), ("圆通速递", "YT"), ("京东物流", "JD")]

ORDER_STATUSES = [
    ("PENDING_PAYMENT", "待付款", 10),
    ("PAID", "已付款待发货", 15),
    ("SHIPPED", "已发货", 30),
    ("DELIVERED", "已送达", 25),
    ("COMPLETED", "已完成", 15),
    ("CANCELLED", "已取消", 5),
]

AFTER_SALE_TYPES = [("REFUND", "退款"), ("RETURN", "退货"), ("EXCHANGE", "换货")]
AFTER_SALE_STATUSES = [("PROCESSING", "处理中"), ("APPROVED", "已通过"), ("REJECTED", "已拒绝"), ("COMPLETED", "已完成")]
AFTER_SALE_REASONS = ["商品与描述不符", "质量问题", "发错货", "少件", "不喜欢", "未收到货"]


def _product_specs(category: str) -> dict[str, str]:
    specs_pool = {
        "运动鞋服": {"尺码": "38-45", "颜色": "黑色/白色/灰色", "材质": "网面+橡胶"},
        "数码配件": {"颜色": "黑色/白色", "保修": "一年", "接口": "USB-C"},
        "生活用品": {"容量": "500ml", "材质": "不锈钢/陶瓷", "适用": "日常"},
        "箱包": {"尺寸": "20/24/28寸", "材质": "ABS+PC", "颜色": "黑色/银色"},
        "家纺": {"尺寸": "1.5m/1.8m", "材质": "纯棉", "颜色": "米白/灰色"},
        "厨房电器": {"容量": "4L", "功率": "1500W", "保修": "一年"},
        "家具": {"颜色": "原木色/黑色", "承重": "120kg", "安装": "需自行安装"},
        "美妆个护": {"规格": "套装", "适用肤质": "通用", "保质期": "三年"},
        "图书": {"装帧": "平装", "语言": "中文", "适读年龄": "6岁以上"},
        "家居": {"颜色": "暖白", "材质": "ABS/玻璃", "尺寸": "标准"},
        "服饰": {"尺码": "均码", "材质": "羊毛混纺", "颜色": "驼色/灰色"},
    }
    return specs_pool.get(category, {"规格": "标准"})


def build_products(rng: random.Random) -> list[dict]:
    products = []
    stock_override = {"PRODUCT_016": 0, "PRODUCT_026": 0}
    for product_id, name, category, price, status in PRODUCTS:
        products.append(
            {
                "id": product_id,
                "name": name,
                "category": category,
                "price": price,
                "stock": stock_override.get(product_id, rng.randint(5, 200)),
                "status": status,
                "status_label": {"ON_SALE": "在售", "OFF_SALE": "已下架"}[status],
                "description": f"{name}，{category}类目热销商品。",
                "specs": _product_specs(category),
            }
        )
    return products


def build_users() -> list[dict]:
    users = []
    for index, name in enumerate(USER_NAMES, start=1):
        city, street = CITIES[(index - 1) % len(CITIES)]
        users.append(
            {
                "id": f"USER_{index:03d}",
                "name": name,
                "phone_masked": f"1{rng_phone(index)}****{index:02d}",
                "default_address": f"{city}{street}{index}号楼{index}单元",
            }
        )
    return users


def rng_phone(index: int) -> str:
    prefixes = ["38", "39", "50", "51", "86", "87", "35", "36"]
    return prefixes[index % len(prefixes)]


def build_orders(rng: random.Random, users: list[dict], products: list[dict]) -> list[dict]:
    status_pool: list[tuple[str, str]] = []
    for status, label, count in ORDER_STATUSES:
        status_pool.extend([(status, label)] * count)
    rng.shuffle(status_pool)

    orders: list[dict] = []
    base = datetime(2026, 10, 20, 9, 0, tzinfo=TZ)
    order_index = 1

    # 每个用户先保底 3 单，再随机补足到 100 单，避免出现没有订单的用户
    plan: list[str] = []
    for user in users:
        plan.extend([user["id"]] * 3)
    while len(plan) < 100:
        plan.append(rng.choice(users)["id"])
    plan = plan[:100]
    rng.shuffle(plan)

    for user_id, (status, status_label) in zip(plan, status_pool):
        user = next(item for item in users if item["id"] == user_id)
        item_count = rng.randint(1, 3)
        chosen_products = rng.sample(products, item_count)
        items = []
        total_amount = 0.0
        for product in chosen_products:
            quantity = rng.randint(1, 2)
            unit_price = product["price"]
            total_amount += unit_price * quantity
            items.append(
                {
                    "product_id": product["id"],
                    "product_name": product["name"],
                    "quantity": quantity,
                    "unit_price": unit_price,
                }
            )

        created_at = base + timedelta(
            days=rng.randint(0, 32),
            hours=rng.randint(0, 12),
            minutes=rng.randint(0, 59),
        )
        # 部分订单使用备用地址，制造「地址改过」的素材
        address = user["default_address"]
        if order_index % 7 == 0:
            address = address + "（备选：公司前台代收）"

        orders.append(
            {
                "id": f"ORDER_{order_index:03d}",
                "user_id": user_id,
                "status": status,
                "status_label": status_label,
                "total_amount": round(total_amount, 2),
                "created_at": created_at.isoformat(),
                "address": address,
                "items": items,
            }
        )
        order_index += 1

    # 固定几条边界订单，方便测试脚本稳定引用
    orders[0]["status"], orders[0]["status_label"] = "SHIPPED", "已发货"  # ORDER_001
    orders[1]["status"], orders[1]["status_label"] = "SHIPPED", "已发货"  # ORDER_002 无物流
    orders[2]["status"], orders[2]["status_label"] = "DELIVERED", "已送达"  # ORDER_003 有售后
    orders[3]["status"], orders[3]["status_label"] = "CANCELLED", "已取消"  # ORDER_004
    orders[16]["status"], orders[16]["status_label"] = "SHIPPED", "已发货"  # ORDER_017 无物流
    orders[30]["status"], orders[30]["status_label"] = "SHIPPED", "已发货"  # ORDER_031 无物流
    return orders


def build_logistics(rng: random.Random, orders: list[dict]) -> list[dict]:
    records: list[dict] = []
    # 已发货但物流未揽收的订单，制造「查不到轨迹」场景
    no_logistics = {"ORDER_002", "ORDER_017", "ORDER_031"}

    for order in orders:
        if order["status"] not in {"SHIPPED", "DELIVERED", "COMPLETED"}:
            continue
        if order["id"] in no_logistics:
            continue

        carrier, prefix = rng.choice(CARRIERS)
        tracking_no = f"{prefix}{rng.randint(10**11, 10**12 - 1)}"
        created_at = datetime.fromisoformat(order["created_at"])

        if order["status"] == "SHIPPED":
            logistics_status, status_label = "IN_TRANSIT", "运输中"
            trace_labels = ["已揽收", "到达转运中心", "发往目的地"]
        else:
            logistics_status, status_label = "DELIVERED", "已签收"
            trace_labels = ["已揽收", "到达转运中心", "派送中", "已签收"]

        traces = [
            {
                "time": (created_at + timedelta(days=index + 1, hours=index * 3)).isoformat(),
                "description": label,
            }
            for index, label in enumerate(trace_labels)
        ]
        records.append(
            {
                "order_id": order["id"],
                "carrier": carrier,
                "tracking_no": tracking_no,
                "status": logistics_status,
                "status_label": status_label,
                "traces": traces,
            }
        )
    return records


def build_after_sales(rng: random.Random, orders: list[dict]) -> list[dict]:
    eligible = [order for order in orders if order["status"] in {"SHIPPED", "DELIVERED", "COMPLETED"}]
    # 固定 ORDER_003 带售后，作为测试脚本的稳定锚点
    guaranteed = [order for order in eligible if order["id"] == "ORDER_003"]
    rest = [order for order in eligible if order["id"] != "ORDER_003"]
    chosen = guaranteed + rng.sample(rest, 19)
    records = []
    for index, order in enumerate(chosen, start=1):
        after_sale_type, type_label = rng.choice(AFTER_SALE_TYPES)
        status, status_label = rng.choice(AFTER_SALE_STATUSES)
        created_at = datetime.fromisoformat(order["created_at"]) + timedelta(days=rng.randint(2, 10))
        records.append(
            {
                "id": f"AFTER_SALE_{index:03d}",
                "order_id": order["id"],
                "user_id": order["user_id"],
                "type": after_sale_type,
                "type_label": type_label,
                "status": status,
                "status_label": status_label,
                "reason": rng.choice(AFTER_SALE_REASONS),
                "created_at": created_at.isoformat(),
                "updated_at": (created_at + timedelta(days=rng.randint(1, 5))).isoformat(),
            }
        )
    return records


POLICIES: dict[str, str] = {
    "七天无理由退货政策.md": """# 七天无理由退货政策

1. 消费者自签收之日起 7 天内，对支持七天无理由退货的商品，可申请无理由退货。
2. 商品需保持完好、不影响二次销售，配件、赠品、包装需一并寄回。
3. 以下商品不适用：定制类、鲜活易腐、已拆封的贴身用品、数字内容等。
4. 无理由退货的运费由消费者承担；商品质量问题的运费由平台或商家承担。
""",
    "退款时效说明.md": """# 退款时效说明

1. 未发货订单申请退款，审核通过后 1 个工作日内原路退回。
2. 已发货订单需先拒收或签收后退货，商家收到退货并验收后 1-3 个工作日退款。
3. 支付渠道到账时间：余额即时，银行卡 1-3 个工作日，信用卡 3-7 个工作日。
4. 退款进度可在「我的订单 - 售后详情」中查看。
""",
    "运费承担规则.md": """# 运费承担规则

1. 商品质量问题、发错货、少件导致的退换货，运费由商家承担。
2. 七天无理由退货，运费由消费者承担，若订单含有运费险可按保险规则理赔。
3. 换货产生的二次配送费，质量问题由商家承担，非质量问题由消费者承担。
""",
    "售后申请条件.md": """# 售后申请条件

1. 退款、退货、换货需在订单完成后 15 天内发起，超时需联系人工客服。
2. 同一订单同一商品仅支持一次进行中的售后申请。
3. 申请时需提供问题描述与凭证，质量问题建议上传照片。
4. 定制商品、已激活的数码产品不支持无理由退货，质量问题按保修政策处理。
""",
    "发票与优惠券规则.md": """# 发票与优惠券规则

1. 订单完成后可申请电子发票，退款后已开发票需冲红。
2. 优惠券在退款时按实际支付金额比例退回，过期优惠券不补发。
3. 满减、秒杀等促销商品退款按实付金额计算，不退还优惠权益。
""",
}


def main() -> None:
    rng = random.Random(SEED)
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)

    products = build_products(rng)
    users = build_users()
    orders = build_orders(rng, users, products)
    logistics = build_logistics(rng, orders)
    after_sales = build_after_sales(rng, orders)

    payloads = {
        "products.json": products,
        "users.json": users,
        "orders.json": orders,
        "logistics.json": logistics,
        "after_sales.json": after_sales,
    }
    for file_name, payload in payloads.items():
        (FIXTURE_DIR / file_name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    policies_dir = FIXTURE_DIR / "policies"
    policies_dir.mkdir(exist_ok=True)
    for file_name, content in POLICIES.items():
        (policies_dir / file_name).write_text(content, encoding="utf-8")

    summary = {
        "seed": SEED,
        "products": len(products),
        "users": len(users),
        "orders": len(orders),
        "logistics": len(logistics),
        "after_sales": len(after_sales),
        "policies": len(POLICIES),
        "edge_cases": {
            "orders_without_logistics": ["ORDER_002", "ORDER_017", "ORDER_031"],
            "cancelled_order": "ORDER_004",
            "order_with_after_sale": "ORDER_003",
            "off_sale_product": "PRODUCT_016",
            "out_of_stock_product": "PRODUCT_026",
        },
    }
    (FIXTURE_DIR / "_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
