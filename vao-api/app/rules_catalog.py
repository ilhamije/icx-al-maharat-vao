"""The checks the plan lists as examples (plan v2.1, section 9, table "Example checks").

None of them runs yet: the audit engine is not built, so switching one off only stores the choice.
When an engine check is built, it must read its switch from rule_settings before it raises a finding.
Arabic wording is the plan's own text and still needs native review.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Area:
    key: str
    name_en: str
    name_ar: str


@dataclass(frozen=True)
class Check:
    code: str
    area: str
    name_en: str
    name_ar: str


AREAS: list[Area] = [
    Area('entry', 'Entry correctness', 'صحة القيد'),
    Area('coa', 'Chart of accounts', 'شجرة الحسابات'),
    Area('vat', 'VAT and e-invoicing', 'الضريبة والفوترة الإلكترونية'),
    Area('complete', 'Completeness', 'الاكتمال'),
    Area('reason', 'Reasonableness', 'المنطقية'),
    Area('fraud', 'Fraud patterns', 'أنماط الاحتيال'),
    Area('period', 'Period and cut-off', 'الفترات والقطع'),
    Area('balance', 'Balance sheet health', 'سلامة المركز المالي'),
]

CHECKS: list[Check] = [
    Check('account_type_mismatch', 'entry', 'Account type does not fit the journal or partner (e.g. a supplier bill posted to a revenue account)', 'نوع الحساب لا يناسب الدفتر أو الشريك (مثل فاتورة مورد على حساب إيرادات)'),
    Check('tax_missing_or_wrong', 'entry', 'Tax missing or wrong rate', 'ضريبة ناقصة أو بنسبة خاطئة'),
    Check('wrong_currency_rate', 'entry', 'Wrong currency rate', 'سعر صرف خاطئ'),
    Check('weak_narration', 'entry', 'Missing or meaningless narration', 'بيان ناقص أو بلا معنى'),
    Check('missing_attachment', 'entry', 'Missing attachment', 'مرفق ناقص'),
    Check('manual_control_account', 'entry', 'Manual entry on a control account', 'قيد يدوي على حساب مراقبة'),
    Check('duplicate_account_names', 'coa', 'Duplicate or near-duplicate Arabic account names', 'أسماء حسابات عربية مكررة أو متشابهة'),
    Check('account_type_or_reconcile_flag', 'coa', 'Wrong account type or reconcile flag', 'نوع حساب أو خاصية تسوية خاطئة'),
    Check('accounts_unused_12m', 'coa', 'Accounts unused for 12 months', 'حسابات غير مستخدمة منذ 12 شهرًا'),
    Check('old_suspense_balance', 'coa', 'Suspense accounts with old balances', 'حسابات معلّقة بأرصدة قديمة'),
    Check('abnormal_balance_sign', 'coa', 'Abnormal balance sign', 'رصيد بإشارة غير طبيعية'),
    Check('vat_account_mismatch', 'vat', 'VAT account does not reconcile to invoices', 'حساب الضريبة لا يتطابق مع الفواتير'),
    Check('no_vat_number_b2b', 'vat', 'B2B invoice without customer VAT number', 'فاتورة لمنشأة بلا رقم ضريبي'),
    Check('vat_class_mismatch', 'vat', 'Standard-rated item marked exempt or zero-rated', 'صنف خاضع مُصنَّف معفى أو صفري'),
    Check('blocked_input_vat', 'vat', 'Input VAT claimed on blocked items', 'خصم ضريبة مدخلات على بنود غير قابلة للخصم'),
    Check('credit_note_no_invoice', 'vat', 'Credit note without a linked invoice', 'إشعار دائن بلا فاتورة مرتبطة'),
    Check('sequence_gap', 'complete', 'Gaps in invoice or voucher sequences', 'فجوات في تسلسل الفواتير أو السندات'),
    Check('delivered_not_invoiced', 'complete', 'Delivered not invoiced', 'مُسلَّم غير مفوتر'),
    Check('invoiced_not_delivered', 'complete', 'Invoiced not delivered', 'مفوتر غير مُسلَّم'),
    Check('unreconciled_bank_line', 'complete', 'Unreconciled bank lines', 'حركات بنكية غير مسوّاة'),
    Check('drafts_in_closed_period', 'complete', 'Drafts left in a closed period', 'مسودات في فترة مقفلة'),
    Check('recurring_expense_missing', 'complete', 'Recurring expense missing this month', 'مصروف دوري غائب هذا الشهر'),
    Check('amount_outlier', 'reason', 'Amount far outside the usual range for this partner or account', 'مبلغ خارج النطاق المعتاد لهذا الشريك أو الحساب'),
    Check('margin_change', 'reason', 'Sudden margin change by product', 'تغيّر مفاجئ في هامش منتج'),
    Check('expense_vs_sales_growth', 'reason', 'Expense growing faster than sales', 'مصروف ينمو أسرع من المبيعات'),
    Check('negative_cash_or_stock', 'reason', 'Negative cash or stock', 'نقد أو مخزون بالسالب'),
    Check('dup_payment', 'fraud', 'Duplicate invoice or payment', 'فاتورة أو دفعة مكررة'),
    Check('split_payments', 'fraud', 'Payments split just under an approval limit', 'تجزئة دفعات تحت حد الاعتماد'),
    Check('supplier_bank_change', 'fraud', 'Supplier bank account changed shortly before payment', 'تغيير حساب المورد البنكي قبيل الدفع'),
    Check('same_user_create_approve', 'fraud', 'Same user creates and approves', 'نفس المستخدم ينشئ ويعتمد'),
    Check('unusual_hours_backdating', 'fraud', 'Unusual hours or backdating', 'أوقات غير معتادة أو تأريخ رجعي'),
    Check('round_payment', 'fraud', 'Round-number payments', 'مبالغ مقرّبة'),
    Check('new_supplier_large_payment', 'fraud', 'New supplier with a large first payment', 'مورد جديد بدفعة أولى كبيرة'),
    Check('benford_deviation', 'fraud', "Benford's-law deviation", 'انحراف عن قانون بنفورد'),
    Check('closed_period_posting', 'period', 'Entries posted to a closed period', 'قيود في فترة مقفلة'),
    Check('wrong_month_cutoff', 'period', 'Revenue or expense in the wrong month', 'إيراد أو مصروف في شهر خاطئ'),
    Check('large_reversal_after_period_end', 'period', 'Large reversals just after period end', 'عكوس كبيرة بعد نهاية الفترة مباشرة'),
    Check('receivables_payables_ageing', 'balance', 'Receivables and payables ageing', 'أعمار الذمم'),
    Check('stock_value_vs_quantity', 'balance', 'Stock value against quantity', 'قيمة المخزون مقابل الكمية'),
    Check('fixed_assets_no_depreciation', 'balance', 'Fixed assets without depreciation', 'أصول ثابتة بلا إهلاك'),
    Check('accruals_not_released', 'balance', 'Accruals and prepayments not released', 'مستحقات ومقدمات غير مُطفأة'),
    Check('equity_without_documents', 'balance', 'Equity movements without documents', 'حركات حقوق ملكية بلا مستندات'),
]

CHECK_CODES = {c.code for c in CHECKS}
assert len(CHECK_CODES) == len(CHECKS), "duplicate check code"
