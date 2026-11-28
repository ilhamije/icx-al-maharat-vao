"""Demo findings, so the Review Queue and Alerts screens can be seen before the review engine and
the Odoo sync exist. Every row is marked source="demo" and the app labels it. Never run this on a
real client's database: the CLI refuses unless --yes-demo is given."""

import uuid

from app.models import Finding, Proposal

E = lambda en, ar, v: {"label_en": en, "label_ar": ar, "value": v}  # noqa: E731
M = lambda en, ar, v: {"label_en": en, "label_ar": ar, "value": v, "kind": "amount"}  # noqa: E731  an amount: a plain number

DEMO: list[dict] = [
    {
        "rule_code": "dup_payment",
        "layer": 1,
        "score": 92,
        "reference": "DEMO-PAY-0001",
        "title_en": "Possible duplicate payment",
        "title_ar": "دفعة مكررة محتملة",
        "explanation_en": "Two payments to the same supplier for the same amount were posted two days apart, with the same bank reference.",
        "explanation_ar": "تم تسجيل دفعتين لنفس المورد بنفس المبلغ بفارق يومين وبنفس المرجع البنكي.",
        "evidence": [E("Supplier", "المورد", "Demo Supplier A"), M("Amount", "المبلغ", "12500.00"), E("Days apart", "الفارق بالأيام", "2")],
        "proposal": {
            "summary": "Reverse the second payment and ask the supplier for a credit note or refund.",
            "lines": [
                {"account": "Accounts payable", "debit": "12500.00", "credit": "0"},
                {"account": "Bank", "debit": "0", "credit": "12500.00"},
            ],
        },
    },
    {
        "rule_code": "supplier_bank_change",
        "layer": 1,
        "score": 81,
        "reference": "DEMO-SUP-0007",
        "title_en": "Supplier bank account changed before payment",
        "title_ar": "تغيير حساب المورد البنكي قبل الدفع",
        "explanation_en": "The bank account of this supplier was changed 3 days before a large payment, by a user who does not usually edit suppliers.",
        "explanation_ar": "تم تغيير الحساب البنكي لهذا المورد قبل ثلاثة أيام من دفعة كبيرة بواسطة مستخدم لا يعدّل الموردين عادة.",
        "evidence": [E("Changed by", "غُيّر بواسطة", "Demo User 1"), E("Days before payment", "الأيام قبل الدفع", "3")],
        "proposal": None,
    },
    {
        "rule_code": "no_vat_number_b2b",
        "layer": 1,
        "score": 63,
        "reference": "DEMO-INV-0042",
        "title_en": "B2B invoice without customer VAT number",
        "title_ar": "فاتورة بين شركات دون رقم ضريبي للعميل",
        "explanation_en": "A standard-rated invoice to a company has no VAT number on the customer record, which e-invoicing requires.",
        "explanation_ar": "فاتورة خاضعة للضريبة موجهة لشركة بلا رقم ضريبي في سجل العميل، وهو مطلوب للفوترة الإلكترونية.",
        "evidence": [E("Customer", "العميل", "Demo Customer B"), E("Tax", "الضريبة", "15%")],
        "proposal": {"summary": "Add the customer's VAT number, then re-issue the e-invoice.", "lines": []},
    },
    {
        "rule_code": "amount_outlier",
        "layer": 2,
        "score": 55,
        "reference": "DEMO-BILL-0310",
        "title_en": "Amount far above the usual range",
        "title_ar": "مبلغ أعلى بكثير من المعتاد",
        "explanation_en": "This bill is about 6 times larger than this supplier's usual bills over the last 12 months.",
        "explanation_ar": "هذه الفاتورة أكبر بحوالي 6 مرات من فواتير هذا المورد المعتادة خلال آخر 12 شهراً.",
        "evidence": [M("Amount", "المبلغ", "48000.00"), M("Usual median", "الوسيط المعتاد", "7900.00")],
        "proposal": None,
    },
    {
        "rule_code": "weak_narration",
        "layer": 3,
        "score": 44,
        "reference": "DEMO-JE-2210",
        "title_en": "Narration does not explain the entry",
        "title_ar": "البيان لا يوضح القيد",
        "explanation_en": "A manual entry of 9,300.00 on a control account has the narration \"adjustment\" and no attachment.",
        "explanation_ar": "قيد يدوي بمبلغ 9,300.00 على حساب رقابي بيانه «تسوية» ودون مرفق.",
        "evidence": [E("Narration", "البيان", "adjustment"), E("Attachment", "المرفق", "none")],
        "proposal": None,
    },
    {
        "rule_code": "round_payment",
        "layer": 2,
        "score": 28,
        "reference": "DEMO-PAY-0112",
        "title_en": "Round-number payment",
        "title_ar": "دفعة بمبلغ مُدوَّر",
        "explanation_en": "A payment of exactly 20,000.00 to a supplier whose payments are normally not round.",
        "explanation_ar": "دفعة بمبلغ 20,000.00 بالضبط لمورد لا تكون دفعاته مدوّرة عادة.",
        "evidence": [E("Amount", "المبلغ", "20,000.00")],
        "proposal": None,
    },
    {
        "rule_code": "unreconciled_bank_line",
        "layer": 1,
        "score": 18,
        "reference": "DEMO-BANK-0098",
        "title_en": "Bank line unreconciled for 45 days",
        "title_ar": "بند بنكي غير مسوّى منذ 45 يوماً",
        "explanation_en": "A bank statement line has stayed unreconciled for 45 days.",
        "explanation_ar": "بند في كشف الحساب البنكي بقي غير مسوّى 45 يوماً.",
        "evidence": [E("Age (days)", "العمر بالأيام", "45")],
        "proposal": None,
    },
]


def build_demo() -> tuple[list[Finding], list[Proposal]]:
    findings: list[Finding] = []
    proposals: list[Proposal] = []
    for d in DEMO:
        f = Finding(
            id=uuid.uuid4(),
            source="demo",
            rule_code=d["rule_code"],
            layer=d["layer"],
            score=d["score"],
            reference=d["reference"],
            title_en=d["title_en"],
            title_ar=d["title_ar"],
            explanation_en=d["explanation_en"],
            explanation_ar=d["explanation_ar"],
            evidence=d["evidence"],
            currency="SAR",
        )
        findings.append(f)
        if d["proposal"]:
            proposals.append(Proposal(finding_id=f.id, summary=d["proposal"]["summary"], lines=d["proposal"]["lines"]))
    return findings, proposals
