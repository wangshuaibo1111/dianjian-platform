"""Build benchmark/v2/knowledge_base.

v2 = v1's 16 docs + 25 new docs (longer, overlapping, hard negatives).
Run:
    python benchmark/v2/build_kb.py
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

V2_DIR = Path(__file__).resolve().parent
BENCH_DIR = V2_DIR.parent
V1_KB = BENCH_DIR / "knowledge_base"
V2_KB = V2_DIR / "knowledge_base"


NEW_DOCS = {
    "refund_policy_v0_2024.md": """# 退款政策（2024 版）

生效时间：2024-01-01 至 2024-12-31

1. 消费者自签收之日起 5 天内可申请无理由退款。
2. 生鲜、定制商品、已拆封的贴身用品不支持无理由退款。
3. 退款审核通过后 1-3 个工作日到账。
4. 超过 5 天的退款申请需联系人工客服。
5. 本版本已于 2024-12-31 到期，2025 版起退款时效调整为 7 天。
6. 2024 版不支持会员免运费退款权益。
""",
    "refund_policy_v4_draft_2028.md": """# 退款政策（2028 草案，尚未生效）

生效时间：2028-01-01 起（草案，当前不适用）

1. 消费者自签收之日起 45 天内可申请无理由退款。
2. 生鲜、定制商品、已拆封的贴身用品不支持无理由退款。
3. 退款审核通过后 1 个工作日到账。
4. 超过 45 天的退款申请需人工审核。
5. 本版本尚未生效，2027-12-31 前仍适用 2026 版政策。
6. 草案内容可能调整，以正式公告为准。
""",
    "refund_policy_cross_border.md": """# 跨境订单退款政策

1. 跨境订单自签收之日起 10 天内可申请无理由退款。
2. 跨境订单退款需扣除国际运费和已产生的关税。
3. 关税退还以海关实际退回为准，一般 7-15 个工作日。
4. 生鲜、定制商品不支持跨境无理由退款。
5. 跨境订单退款审核通过后 5-10 个工作日到账。
6. 超过 10 天的跨境退款需联系跨境专线客服。
7. 本政策仅适用于跨境订单，国内订单适用 2026 版退款政策。
8. 跨境订单不支持修改收货地址。
""",
    "refund_scam_warning_v2.md": """# 退款诈骗防范指南（详细版）

1. 平台不会要求提供银行卡密码、验证码或支付密码。
2. 不要点击短信或邮件中的退款链接。
3. 不要下载陌生 App，也不要开启屏幕共享。
4. 所有退款都在订单页操作，款项按原支付路径退回。
5. 自称客服要求转账到“安全账户”的都是诈骗。
6. 官方客服热线：400-000-0000。
7. 发现诈骗请立即报警，并联系平台冻结相关订单。
8. 本文不包含退款时效、到账时间或退款金额规则。
""",
    "logistics_faq_cross_border.md": """# 跨境物流常见问题

1. 跨境订单一般 10-15 天送达，偏远地区 15-20 天。
2. 海关清关一般需要 1-3 个工作日。
3. 清关资料不全可能导致延误，需及时补充身份证信息。
4. 跨境物流单号可在“我的订单-跨境物流”查询。
5. 关税由消费者承担，具体以海关通知为准。
6. 跨境订单不支持修改收货地址，下单前请确认。
7. 国内物流时效见普通物流常见问题。
""",
    "logistics_faq_cold_chain.md": """# 冷链物流常见问题

1. 冷链商品（生鲜、冰淇淋、疫苗等）使用冷链专送。
2. 冷链配送时效为 24-48 小时，偏远地区不配送。
3. 冷链包裹签收时请检查冰袋和温度标签。
4. 温度异常请在 2 小时内拍照并联系客服。
5. 冷链商品不支持拒收后退款，需按售后流程处理。
6. 冷链配送范围以商品页说明为准。
7. 普通商品时效见普通物流常见问题。
""",
    "coupon_rules_double12.md": """# 双 12 优惠券规则

1. 双 12 活动时间：2026-12-01 至 2026-12-12。
2. 双 12 券满 200 减 30，可与平台满减叠加。
3. 同一订单最多使用 2 张双 12 券。
4. 双 12 券不与秒杀券叠加。
5. 使用双 12 券的订单退款时，未过期券可继续使用，已过期不补发。
6. 双 12 券不兑换现金，不找零。
7. 具体规则以活动页为准。
""",
    "coupon_campaigns_new_user.md": """# 新人优惠券规则

1. 新用户注册后 7 天内可领取新人券包。
2. 新人券包包含满 99 减 20 和满 199 减 40 各一张。
3. 新人券仅限首单使用，不可叠加。
4. 新人券不与其他优惠券叠加，可与平台满减叠加。
5. 新人券过期不补发。
6. 退款时未过期券可继续使用。
7. 同一手机号或设备视为同一用户。
""",
    "exchange_policy_appliances.md": """# 家电换货政策

1. 家电签收后 15 天内，质量问题可申请换货。
2. 换货需保留原包装、配件、说明书和赠品。
3. 大家电换货由平台安排上门取件。
4. 换货不支持修改型号或颜色。
5. 质量问题换货往返运费由平台承担。
6. 人为损坏不支持换货。
7. 超过 15 天只能走维修流程。
""",
    "warranty_policy_appliances.md": """# 家电保修政策

1. 大家电自签收之日起享受 2 年保修。
2. 小家电享受 1 年保修。
3. 保修范围包括非人为损坏的性能故障。
4. 人为损坏、进液、私自拆修不在保修范围。
5. 保修期内维修免费，保修期外收取材料费和人工费。
6. 保修需提供订单号和购买凭证。
7. 家电保修不等同于退货。
""",
    "warranty_policy_digital.md": """# 数码产品保修政策

1. 手机、平板、耳机等数码产品享受 1 年保修。
2. 笔记本、台式机享受 1 年保修。
3. 保修范围包括非人为损坏的性能故障。
4. 进液、摔坏、私自拆修不在保修范围。
5. 保修期内维修免费。
6. 保修需提供订单号和序列号。
7. 数码产品保修不等同于退货。
""",
    "invoice_policy_business.md": """# 企业发票规则

1. 企业订单可申请增值税普通发票或专用发票。
2. 企业抬头需提供税号、公司名称和注册地址。
3. 增值税专用发票需提供一般纳税人证明。
4. 企业发票一般 3-5 个工作日开具。
5. 发票内容按商品明细开具，不支持改为“办公用品”等无关类目。
6. 退款订单需先退回发票或提供作废说明。
7. 个人发票规则见发票规则文档。
""",
    "member_policy_enterprise.md": """# 企业会员权益

1. 企业会员按年采购额分为银卡、金卡、黑卡。
2. 企业银卡年采购满 1 万元，金卡满 5 万元，黑卡满 20 万元。
3. 企业金卡享受专属客户经理。
4. 企业黑卡享受账期结算和优先发货。
5. 企业会员不参与个人积分活动。
6. 企业会员退款按企业合同约定执行。
7. 个人会员规则见会员权益文档。
""",
    "shipping_fee_remote.md": """# 偏远地区运费规则

1. 新疆、西藏、内蒙古部分偏远地区不参与满 99 包邮。
2. 偏远地区订单满 199 元包邮。
3. 偏远地区未满 199 元加收 15 元运费。
4. 大家电偏远地区运费按商品页说明计算。
5. 偏远地区配送时效为 7-10 天。
6. 偏远地区退款退回运费由消费者承担，质量问题除外。
7. 普通地区运费规则见运费规则文档。
""",
    "after_sales_process_express.md": """# 极速售后流程

1. 极速售后适用于金卡及以上会员。
2. 在“我的订单-申请售后”选择“极速售后”。
3. 平台承诺 12 小时内完成审核。
4. 审核通过后 1 个工作日内退款或安排换货。
5. 极速售后不支持修改订单商品。
6. 如审核不通过，可在 3 天内申请人工复核。
7. 普通售后审核时效见售后流程文档。
""",
    "payment_faq.md": """# 支付常见问题

1. 平台支持支付宝、微信支付、银行卡支付。
2. 部分商品支持花呗分期和信用卡分期。
3. 支付失败请检查余额、限额和网络状态。
4. 同一订单 30 分钟内未支付会自动取消。
5. 支付问题请联系支付客服，售后问题请联系售后客服。
6. 平台不会要求提供支付密码或验证码。
""",
    "account_security.md": """# 账号安全常见问题

1. 忘记密码可在登录页通过绑定手机号重置。
2. 修改手机号需通过原手机号验证。
3. 账号注销需在“设置-账号安全”提交申请，7 个工作日内处理。
4. 建议开启两步验证。
5. 不要向任何人透露验证码或密码。
6. 账号安全问题与售后政策无关。
""",
    "product_catalog_digital.md": """# 数码商品目录

1. iPhone 15 Pro Max：智能手机，9999 元，256GB，A17 芯片，4800 万像素。
2. 小米 14 Ultra：智能手机，5999 元，256GB，骁龙 8Gen3，徕卡光学。
3. 华为 Mate 60 Pro：智能手机，6999 元，512GB，麒麟 9000S，卫星通信。
4. MacBook Pro 14：笔记本电脑，14999 元，M3 芯片，18 小时续航。
5. AirPods Pro 2：耳机，1899 元，H2 芯片，主动降噪。
6. 索尼 WH-1000XM5：耳机，2999 元，30 小时续航。
7. 以上商品享受数码产品 1 年保修。
""",
    "product_catalog_beauty.md": """# 美妆商品目录

1. SK-II 神仙水：护肤精华水，1399 元，230ml，PITERA 成分。
2. 雅诗兰黛小棕瓶：精华，899 元，50ml，夜间修护。
3. 兰蔻小黑瓶：精华，1080 元，50ml，肌底修护。
4. 欧莱雅复颜霜：面霜，299 元，50ml，抗初老。
5. 美妆商品拆封后不支持无理由退款。
6. 美妆商品质量问题请在签收后 7 天内申请售后。
7. 以上价格为日常价，活动价以商品页为准。
""",
    "product_catalog_toys.md": """# 玩具商品目录

1. LEGO 兰博基尼：机械组，2999 元，3696 颗粒，1:8 比例。
2. LEGO 保时捷 911：机械组，1499 元，1458 颗粒。
3. 乐高城市系列消防局：899 元，1001 颗粒。
4. 万代高达模型：299 元，1:144 比例。
5. 玩具商品签收后 7 天内可申请无理由退款。
6. 已拆封的拼装模型不支持无理由退款。
7. 以上价格以商品页为准。
""",
    "beauty_return_policy.md": """# 美妆退货政策

1. 已拆封的化妆品不支持无理由退款。
2. 未拆封化妆品签收后 15 天内可申请无理由退款。
3. 化妆品质量问题请在签收后 7 天内拍照并申请售后。
4. 使用后出现过敏，需提供医院证明和产品批次号。
5. 赠品需随主商品一并退回。
6. 美妆商品退款审核通过后 1-3 个工作日到账。
7. 本政策与退款政策冲突时，以本政策为准。
""",
    "compensation_policy.md": """# 配送延误与丢件赔偿

1. 快递延误超过 72 小时，可联系客服申请补偿。
2. 延误补偿为订单实付金额的 5%，最高 20 元。
3. 包裹确认丢失后，按订单实付金额赔偿。
4. 丢件赔偿可选择补发或退款。
5. 赔偿申请需提供订单号和物流截图。
6. 因消费者地址错误导致的延误不赔偿。
7. 赔偿一般在 3 个工作日内处理。
""",
    "loyalty_points_rules.md": """# 会员积分规则

1. 消费 1 元获得 1 积分。
2. 100 积分抵扣 1 元。
3. 积分有效期为 1 年，过期自动清零。
4. 退款订单的积分会扣回。
5. 积分不可提现、不可转让。
6. 活动期间可能有双倍积分。
7. 积分规则与会员等级规则相互独立。
""",
    "return_shipping_rules.md": """# 退货运费规则

1. 无理由退货的退回运费由消费者承担。
2. 质量问题退货的退回运费由平台承担。
3. 退货运费默认 6 元，偏远地区 15 元。
4. 运费险订单可按保险规则理赔。
5. 到付件平台不予签收。
6. 退货运费与配送运费分开计算。
7. 具体金额以退货页面显示为准。
""",
    "privacy_policy.md": """# 隐私与数据安全

1. 平台仅在订单和售后处理范围内使用个人信息。
2. 不会向第三方出售用户个人信息。
3. 身份证信息仅用于跨境清关，使用后按法规脱敏存储。
4. 用户可申请查询、更正或删除个人信息。
5. 数据保留期限为订单完成后 3 年。
6. 如发现信息泄露，请联系隐私保护专员。
7. 本文不涉及退款、物流或优惠券规则。
""",
}


NEW_METADATA = {
    "refund_policy_v0_2024.md": {
        "doc_type": "refund_policy", "version": "v0",
        "effective_from": "2024-01-01T00:00:00",
        "effective_to": "2024-12-31T23:59:59", "is_active": True,
    },
    "refund_policy_v4_draft_2028.md": {
        "doc_type": "refund_policy", "version": "v4",
        "effective_from": "2028-01-01T00:00:00",
        "effective_to": None, "is_active": False,
    },
    "refund_policy_cross_border.md": {"doc_type": "refund_cross_border", "version": "v1", "is_active": True},
    "refund_scam_warning_v2.md": {"doc_type": "refund_safety", "version": "v1", "is_active": True},
    "logistics_faq_cross_border.md": {"doc_type": "logistics_cross_border", "version": "v1", "is_active": True},
    "logistics_faq_cold_chain.md": {"doc_type": "logistics_cold_chain", "version": "v1", "is_active": True},
    "coupon_rules_double12.md": {"doc_type": "coupon", "version": "v1", "is_active": True},
    "coupon_campaigns_new_user.md": {"doc_type": "coupon", "version": "v1", "is_active": True},
    "exchange_policy_appliances.md": {"doc_type": "exchange", "version": "v1", "is_active": True},
    "warranty_policy_appliances.md": {"doc_type": "warranty", "version": "v1", "is_active": True},
    "warranty_policy_digital.md": {"doc_type": "warranty", "version": "v1", "is_active": True},
    "invoice_policy_business.md": {"doc_type": "invoice", "version": "v1", "is_active": True},
    "member_policy_enterprise.md": {"doc_type": "member", "version": "v1", "is_active": True},
    "shipping_fee_remote.md": {"doc_type": "shipping", "version": "v1", "is_active": True},
    "after_sales_process_express.md": {"doc_type": "after_sales", "version": "v1", "is_active": True},
    "payment_faq.md": {"doc_type": "payment", "version": "v1", "is_active": True},
    "account_security.md": {"doc_type": "account", "version": "v1", "is_active": True},
    "product_catalog_digital.md": {"doc_type": "product", "version": "v1", "is_active": True},
    "product_catalog_beauty.md": {"doc_type": "product", "version": "v1", "is_active": True},
    "product_catalog_toys.md": {"doc_type": "product", "version": "v1", "is_active": True},
    "beauty_return_policy.md": {"doc_type": "refund_beauty", "version": "v1", "is_active": True},
    "compensation_policy.md": {"doc_type": "compensation", "version": "v1", "is_active": True},
    "loyalty_points_rules.md": {"doc_type": "loyalty", "version": "v1", "is_active": True},
    "return_shipping_rules.md": {"doc_type": "shipping_return", "version": "v1", "is_active": True},
    "privacy_policy.md": {"doc_type": "privacy", "version": "v1", "is_active": True},
}


def main() -> None:
    V2_KB.mkdir(parents=True, exist_ok=True)
    for source in V1_KB.glob("*.md"):
        shutil.copy2(source, V2_KB / source.name)
    for name, content in NEW_DOCS.items():
        (V2_KB / name).write_text(content, encoding="utf-8")

    metadata = json.loads((V1_KB / "metadata.json").read_text(encoding="utf-8"))
    metadata.update(NEW_METADATA)
    (V2_KB / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"v2 KB: {len(list(V2_KB.glob('*.md')))} docs")
    print(f"metadata entries: {len(metadata)}")


if __name__ == "__main__":
    main()
