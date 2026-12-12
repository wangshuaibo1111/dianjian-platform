"""Build benchmark/v2/eval/dataset.jsonl.

v2 dataset = v1's 60 cases + 40 hard cases:
  - colloquial / paraphrase
  - entity / number / product
  - multi-hop
  - negation / exception
  - cross-border / cold-chain / new policy
  - new version conflicts (2024 / 2028)

Run:
    python benchmark/v2/eval/build_dataset.py
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
V2_DIR = EVAL_DIR.parent
BENCH_DIR = V2_DIR.parent
V1_DATASET = BENCH_DIR / "eval" / "dataset.jsonl"
V2_KB = V2_DIR / "knowledge_base"
OUT = EVAL_DIR / "dataset.jsonl"


def case(cid, category, question, docs, snippets, answer="", should_reject=False):
    return {
        "id": cid,
        "category": category,
        "question": question,
        "gold_doc_names": docs,
        "gold_snippets": snippets,
        "answer_points": [answer] if answer else [],
        "should_reject": should_reject,
    }


NEW_CASES = [
    # ── colloquial / paraphrase (10) ─────────────────────────────
    case("c001", "normal", "买的东西不想要了，多久内能退？",
         ["refund_policy_v2.md"], ["15 天内可申请无理由退款"],
         "签收后 15 天内"),
    case("c002", "normal", "东西还没到，我不想要了，能拒收吗？",
         ["logistics_faq.md"], ["拒收后包裹退回仓库"],
         "可以拒收，仓库签收后 1-3 个工作日处理退款"),
    case("c003", "normal", "快递卡在一个地方好几天了，怎么办？",
         ["logistics_faq.md"], ["72 小时无物流更新"],
         "超过 72 小时联系客服催件"),
    case("c004", "normal", "护肤品拆开用了还能退吗？",
         ["beauty_return_policy.md"], ["已拆封的化妆品不支持无理由退款"],
         "已拆封不支持无理由退款"),
    case("c005", "normal", "会员积分会过期吗？",
         ["loyalty_points_rules.md"], ["积分有效期为 1 年"],
         "有效期为 1 年"),
    case("c006", "normal", "快递丢件了怎么赔？",
         ["compensation_policy.md"], ["按订单实付金额赔偿"],
         "按实付金额赔偿，可补发或退款"),
    case("c007", "normal", "跨境订单多久内可以申请退款？",
         ["refund_policy_cross_border.md"], ["10 天内可申请无理由退款"],
         "签收后 10 天内"),
    case("c008", "normal", "双 12 的券能和满减一起用吗？",
         ["coupon_rules_double12.md"], ["可与平台满减叠加"],
         "可以"),
    case("c009", "normal", "发票开错了能重开吗？",
         ["invoice_policy.md"], ["30 天内申请重开"],
         "30 天内可申请重开"),
    case("c010", "normal", "金卡会员的极速售后审核多久？",
         ["after_sales_process_express.md"], ["12 小时内完成审核"],
         "12 小时内"),

    # ── entity / number / product (8) ────────────────────────────
    case("c011", "normal", "iPhone 15 Pro Max 保修多久？",
         ["warranty_policy_digital.md"], ["1 年保修"],
         "1 年"),
    case("c012", "normal", "小家电保修多久？",
         ["warranty_policy_appliances.md"], ["小家电享受 1 年保修"],
         "1 年"),
    case("c013", "normal", "小米 14 Ultra 多少钱？",
         ["product_catalog_digital.md"], ["5999 元"],
         "5999 元"),
    case("c014", "normal", "MacBook Pro 14 的电池续航多久？",
         ["product_catalog_digital.md"], ["18 小时续航"],
         "18 小时"),
    case("c015", "normal", "AirPods Pro 2 用什么芯片？",
         ["product_catalog_digital.md"], ["H2 芯片"],
         "H2 芯片"),
    case("c016", "normal", "SK-II 神仙水多少毫升？",
         ["product_catalog_beauty.md"], ["230ml"],
         "230ml"),
    case("c017", "normal", "乐高兰博基尼有多少颗粒？",
         ["product_catalog_toys.md"], ["3696 颗粒"],
         "3696 颗粒"),
    case("c018", "normal", "大家电保修几年？",
         ["warranty_policy_appliances.md"],
         ["大家电自签收之日起享受 2 年保修"],
         "2 年"),

    # ── multi-hop (6) ────────────────────────────────────────────
    case("c019", "edge", "会员免运费退款和满 99 包邮能叠加吗？",
         ["shipping_fee.md"], ["会员免运费权益与包邮规则不叠加"],
         "不叠加，按更优惠方式计算"),
    case("c020", "edge", "质量问题退货，运费谁承担，退款多久到账？",
         ["refund_policy_v2.md"],
         ["质量问题由平台承担", "1-3 个工作日到账"],
         "平台承担运费，1-3 个工作日到账"),
    case("c021", "edge", "跨境订单退款，关税和运费怎么处理？",
         ["refund_policy_cross_border.md"],
         ["扣除国际运费和已产生的关税"],
         "扣除国际运费和已产生关税，关税以海关退回为准"),
    case("c022", "edge", "双 12 券退款后还能用吗？",
         ["coupon_rules_double12.md"],
         ["未过期券可继续使用，已过期不补发"],
         "未过期可用，已过期不补发"),
    case("c023", "edge", "发票开错了，退款订单怎么处理？",
         ["invoice_policy.md"],
         ["30 天内申请重开", "退款订单需先退回发票"],
         "30 天内重开，退款前退回发票或作废"),
    case("c024", "edge", "会员积分能抵多少现金？",
         ["loyalty_points_rules.md"], ["100 积分抵扣 1 元"],
         "100 积分抵 1 元"),

    # ── negation / exception (6) ─────────────────────────────────
    case("c025", "edge", "拆封后的化妆品能退吗？",
         ["beauty_return_policy.md"], ["已拆封的化妆品不支持无理由退款"],
         "不能"),
    case("c026", "edge", "定制商品能退吗？",
         ["refund_policy_v2.md"], ["定制商品", "不支持无理由退款"],
         "不支持无理由退款"),
    case("c027", "edge", "超过 15 天还能退吗？",
         ["refund_policy_v2.md"], ["超过 15 天", "联系人工客服"],
         "可尝试联系人工客服审核"),
    case("c028", "edge", "跨境订单支持 7 天无理由吗？",
         ["refund_policy_cross_border.md"], ["10 天内可申请无理由退款"],
         "跨境是 10 天，不是 7 天"),
    case("c029", "edge", "家电换货可以改型号吗？",
         ["exchange_policy_appliances.md"], ["换货不支持修改型号或颜色"],
         "不可以"),
    case("c030", "edge", "冷链商品可以拒收吗？",
         ["logistics_faq_cold_chain.md"], ["冷链商品不支持拒收后退款"],
         "不支持拒收后退款"),

    # ── cross-border / cold-chain / new policy (6) ───────────────
    case("c031", "edge", "冷链配送要多久？",
         ["logistics_faq_cold_chain.md"], ["24-48 小时"],
         "24-48 小时"),
    case("c032", "edge", "跨境物流一般几天？",
         ["logistics_faq_cross_border.md"], ["10-15 天"],
         "10-15 天"),
    case("c033", "edge", "企业发票怎么开？",
         ["invoice_policy_business.md"], ["企业抬头需提供税号"],
         "提供税号、公司名称等；专票需一般纳税人证明"),
    case("c034", "edge", "企业会员和普通会员有什么区别？",
         ["member_policy_enterprise.md"],
         ["企业会员按年采购额分为银卡、金卡、黑卡"],
         "企业会员按年采购额分级，有专属客户经理/账期，不参与个人积分"),
    case("c035", "edge", "偏远地区运费多少？",
         ["shipping_fee_remote.md"], ["偏远地区未满 199 元加收 15 元运费"],
         "满 199 包邮，否则加收 15 元"),
    case("c036", "edge", "支付方式有哪些？",
         ["payment_faq.md"], ["支付宝、微信支付、银行卡支付"],
         "支付宝、微信、银行卡，部分支持分期"),

    # ── new version conflicts (4) ────────────────────────────────
    case("c037", "version_conflict", "2024 版退款政策是几天？",
         ["refund_policy_v0_2024.md"], ["5 天内可申请无理由退款"],
         "2024 版：签收后 5 天内"),
    case("c038", "version_conflict", "2028 草案规定多久？",
         ["refund_policy_v4_draft_2028.md"], ["45 天内可申请无理由退款"],
         "2028 草案：签收后 45 天内"),
    case("c039", "version_conflict", "当前退款政策和 2024 版比多了几天？",
         ["refund_policy_v2.md", "refund_policy_v0_2024.md"],
         ["15 天内可申请无理由退款", "5 天内可申请无理由退款"],
         "15 - 5 = 多 10 天"),
    case("c040", "version_conflict", "2028 草案比当前多几天？",
         ["refund_policy_v4_draft_2028.md", "refund_policy_v2.md"],
         ["45 天内可申请无理由退款", "15 天内可申请无理由退款"],
         "45 - 15 = 多 30 天"),
]


def load_v1_cases() -> list[dict]:
    return [
        json.loads(line)
        for line in V1_DATASET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def validate(cases: list[dict]) -> None:
    texts = {p.name: p.read_text(encoding="utf-8") for p in V2_KB.glob("*.md")}
    errors = []
    for c in cases:
        for snippet in c["gold_snippets"]:
            if not any(snippet in texts.get(name, "") for name in c["gold_doc_names"]):
                errors.append(
                    f"{c['id']}: snippet not found in {c['gold_doc_names']}: {snippet!r}"
                )
        if c["should_reject"] and (c["gold_snippets"] or c["gold_doc_names"]):
            errors.append(f"{c['id']}: should_reject case has gold docs/snippets")
    if errors:
        raise SystemExit("\n".join(errors))


def main() -> None:
    cases = load_v1_cases() + NEW_CASES
    validate(cases)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    counts = Counter(c["category"] for c in cases)
    print(f"Wrote {len(cases)} cases to {OUT}")
    print("Categories:", dict(counts))
    answerable = sum(1 for c in cases if not c["should_reject"])
    print(f"Answerable: {answerable}, should_reject: {len(cases) - answerable}")


if __name__ == "__main__":
    main()
