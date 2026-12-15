"""Fixed words the engine prints itself (labels, stamps, month names) in Arabic and English.

Everything else on a page is content from the spec. Arabic here is formal Modern Standard Arabic
in the register of Egyptian government correspondence; month names are the ones used in Egypt.
"""

from __future__ import annotations

import datetime as _dt
import re

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "horus": "Horus",
        "source": "Source",
        "sources": "Sources",
        "note": "Note",
        "prepared_for": "Prepared for",
        "contents": "Contents",
        "executive_summary": "Executive summary",
        "exhibit": "Exhibit",
        "table": "Table",
        "annex": "Annex",
        "annexes": "Annexes",
        "references": "References",
        "page": "Page",
        "of": "of",
        "recommended": "Recommended",
        "counterfactual": "Counterfactual",
        "decision_requested": "Decision requested",
        "the_options": "The options",
        "recommendation": "Recommendation",
        "what_happens_next": "What happens next",
        "decide_by": "Decision needed by",
        "action": "Action",
        "owner": "Owner",
        "due": "Due",
        "status": "Status",
        "likelihood": "Likelihood",
        "impact": "Impact",
        "low": "Low",
        "high": "High",
        "risk": "Risk",
        "mitigation": "Mitigation",
        "takeaway": "What this means",
        "illustrative": "Illustrative",
        "backup": "Back-up",
        "appendix": "Appendix",
        "agenda": "Agenda",
        "criteria": "Criteria",
        "weight": "Weight",
        "client_decision": "Client decision",
        "milestone": "Milestone",
        "today": "Today",
        "unit": "Unit",
        "to": "To",
        "from": "From",
        "date": "Date",
        "reference": "Reference",
        "subject": "Subject",
        "what_we_ask": "What we ask of you",
        "by_when": "By",
        "who": "Who",
        "exhibit_unavailable": "Exhibit unavailable",
        "heard": "Heard",
        "legend_supportive": "Supportive",
        "legend_conditional": "Supportive with conditions",
        "legend_neutral": "Neutral",
        "legend_opposed": "Opposed",
        "weight_legend": "Circle size = weight in the decision",
        "rating_legend": "Rating against each criterion",
        "rating_0": "Does not meet",
        "rating_4": "Fully meets",
        "continued": "continued",
        "key_figures": "Key figures",
        "decision": "Decision",
        "key_finding": "Key finding",
        "version": "Version",
        "product_line": "An AI agent for government decision-making",
        "illustrative_note": "Illustrative content: the figures, institutions and positions in this document are fictional and are shown to demonstrate the format.",
        "page_of": "Page {n} of {N}",
        "if_late": "What moves if it is late",
        "item": "Item",
        "by": "By",
        "decision_by": "Decision by",
    },
    "ar": {
        "horus": "حورس",
        "source": "المصدر",
        "sources": "المصادر",
        "note": "ملاحظة",
        "prepared_for": "أُعدّ لصالح",
        "contents": "المحتويات",
        "executive_summary": "الملخص التنفيذي",
        "exhibit": "شكل",
        "table": "جدول",
        "annex": "ملحق",
        "annexes": "الملاحق",
        "references": "المراجع",
        "page": "صفحة",
        "of": "من",
        "recommended": "البديل الموصى به",
        "counterfactual": "الوضع المرجعي",
        "decision_requested": "القرار المطلوب",
        "the_options": "البدائل",
        "recommendation": "التوصية",
        "what_happens_next": "ما يلي القرار",
        "decide_by": "موعد القرار",
        "action": "الإجراء",
        "owner": "المسؤول",
        "due": "الموعد",
        "status": "الحالة",
        "likelihood": "الاحتمال",
        "impact": "الأثر",
        "low": "منخفض",
        "high": "مرتفع",
        "risk": "الخطر",
        "mitigation": "المعالجة",
        "takeaway": "ما يعنيه ذلك",
        "illustrative": "بيانات توضيحية",
        "backup": "صفحة داعمة",
        "appendix": "ملحق",
        "agenda": "جدول الأعمال",
        "criteria": "المعايير",
        "weight": "الوزن",
        "client_decision": "قرار الجهة",
        "milestone": "محطة رئيسية",
        "today": "اليوم",
        "unit": "الوحدة",
        "to": "إلى",
        "from": "من",
        "date": "التاريخ",
        "reference": "المرجع",
        "subject": "الموضوع",
        "what_we_ask": "المطلوب من سيادتكم",
        "by_when": "قبل",
        "who": "الجهة",
        "exhibit_unavailable": "تعذّر رسم الشكل",
        "heard": "مَن استُمع إليهم",
        "legend_supportive": "مؤيد",
        "legend_conditional": "مؤيد بشروط",
        "legend_neutral": "محايد",
        "legend_opposed": "معارض",
        "weight_legend": "حجم الدائرة = الوزن في القرار",
        "rating_legend": "التقييم مقابل كل معيار",
        "rating_0": "لا يحقق المعيار",
        "rating_4": "يحقق المعيار كاملًا",
        "continued": "تابع",
        "key_figures": "أرقام رئيسية",
        "decision": "قرار",
        "key_finding": "نتيجة رئيسية",
        "version": "الإصدار",
        "product_line": "وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي",
        "illustrative_note": "محتوى توضيحي: الأرقام والجهات والمواقف الواردة في هذه الوثيقة افتراضية، ووُضعت لبيان الشكل فقط.",
        "page_of": "صفحة {n} من {N}",
        "if_late": "ما الذي يتغير إذا تأخر",
        "item": "البند",
        "by": "الموعد",
        "decision_by": "القرار مطلوب قبل",
    },
}

STATUS: dict[str, dict[str, str]] = {
    "en": {"working_draft": "Working draft", "draft_for_discussion": "Draft for discussion", "final": "Final"},
    "ar": {"working_draft": "مسودة عمل", "draft_for_discussion": "مسودة للنقاش", "final": "نسخة نهائية"},
}

CLASSIFICATION: dict[str, dict[str, str]] = {
    "en": {"public": "Public", "internal": "Internal", "confidential": "Confidential", "restricted": "Restricted"},
    "ar": {"public": "عام", "internal": "داخلي", "confidential": "سري", "restricted": "محظور التداول"},
}

DOC_TYPES: dict[str, dict[str, str]] = {
    "en": {
        "policy_paper": "Policy paper",
        "options_paper": "Options paper",
        "business_case": "Business case",
        "report": "Report",
        "impact_assessment": "Impact assessment",
        "strategy": "Strategy document",
        "note": "Briefing note",
        "memo": "Memo",
        # the document types of `deliverables.type`, so a spec can name its record's type directly
        "decision_memo": "Decision memo",
        "executive_summary": "Executive summary",
        "policy_note": "Policy note",
        "ria_report": "Regulatory impact assessment",
        "regulatory_instrument_outline": "Outline of the regulatory instrument",
        "strategy_document": "Strategy document",
        "operating_model_blueprint": "Operating model blueprint",
        "governance_charter": "Governance charter",
        "transition_plan": "Transition plan",
        "delivery_plan": "Delivery plan",
        "implementation_plan": "Implementation plan",
        "implementation_roadmap": "Implementation roadmap",
        "communication_plan": "Communication plan",
        "workplan_document": "Workplan",
        "financing_options_paper": "Financing options paper",
        "service_design_document": "Service design document",
        "pilot_evaluation_plan": "Pilot evaluation plan",
        "legal_change_inventory": "Inventory of legal changes",
        "capability_plan": "Capability plan",
        "dashboard_specification": "Dashboard specification",
        "appraisal_summary_table": "Appraisal summary",
        "cost_to_serve_summary": "Cost-to-serve summary",
        "status_note": "Status note",
        "meeting_plan": "Meeting plan",
        "minutes": "Minutes",
        "interview_debrief": "Interview debrief",
    },
    "ar": {
        "policy_paper": "ورقة سياسات",
        "options_paper": "ورقة بدائل",
        "business_case": "دراسة جدوى",
        "report": "تقرير",
        "impact_assessment": "تقييم الأثر",
        "strategy": "وثيقة استراتيجية",
        "note": "مذكرة إحاطة",
        "memo": "مذكرة",
        "decision_memo": "مذكرة قرار",
        "executive_summary": "الملخص التنفيذي",
        "policy_note": "مذكرة سياسات",
        "ria_report": "تقرير تقييم الأثر التنظيمي",
        "regulatory_instrument_outline": "الإطار المقترح للأداة التنظيمية",
        "strategy_document": "وثيقة استراتيجية",
        "operating_model_blueprint": "مخطط النموذج التشغيلي",
        "governance_charter": "ميثاق الحوكمة",
        "transition_plan": "خطة الانتقال",
        "delivery_plan": "خطة الإنجاز",
        "implementation_plan": "خطة التنفيذ",
        "implementation_roadmap": "خارطة طريق التنفيذ",
        "communication_plan": "خطة التواصل",
        "workplan_document": "خطة العمل",
        "financing_options_paper": "ورقة بدائل التمويل",
        "service_design_document": "وثيقة تصميم الخدمة",
        "pilot_evaluation_plan": "خطة تقييم المرحلة التجريبية",
        "legal_change_inventory": "حصر التعديلات التشريعية",
        "capability_plan": "خطة بناء القدرات",
        "dashboard_specification": "مواصفات لوحة المتابعة",
        "appraisal_summary_table": "ملخص التقييم",
        "cost_to_serve_summary": "ملخص كلفة تقديم الخدمة",
        "status_note": "مذكرة المتابعة",
        "meeting_plan": "خطة الاجتماع",
        "minutes": "محضر الاجتماع",
        "interview_debrief": "خلاصة المقابلة",
    },
}

CALLOUTS: dict[str, dict[str, str]] = {
    "en": {"decision": "Decision requested", "recommendation": "Recommendation", "finding": "Key finding", "note": "Note", "risk": "Risk", "ask": "What we ask of you"},
    "ar": {"decision": "القرار المطلوب", "recommendation": "التوصية", "finding": "نتيجة رئيسية", "note": "ملاحظة", "risk": "خطر", "ask": "المطلوب"},
}

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "ar": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
}

_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def label(lang: str, key: str) -> str:
    table = LABELS["ar" if lang == "ar" else "en"]
    return table.get(key, LABELS["en"].get(key, key))


def status_label(lang: str, status: str) -> str:
    return STATUS["ar" if lang == "ar" else "en"].get(status, status)


def classification_label(lang: str, value: str | None) -> str:
    if not value:
        return ""
    return CLASSIFICATION["ar" if lang == "ar" else "en"].get(value.strip().lower(), value)


def doc_type_label(lang: str, value: str | None) -> str:
    if not value:
        return ""
    return DOC_TYPES["ar" if lang == "ar" else "en"].get(value, value)


def callout_label(lang: str, kind: str) -> str:
    return CALLOUTS["ar" if lang == "ar" else "en"].get(kind, kind)


def format_date(value, lang: str) -> str:
    """ISO dates become '13 December 2026' or '13 ديسمبر 2026'; any other text is kept as written."""
    if value is None:
        return ""
    if isinstance(value, (_dt.date, _dt.datetime)):
        year, month, day = value.year, value.month, value.day
    else:
        match = _ISO.match(str(value).strip())
        if not match:
            return str(value)
        year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    if not 1 <= month <= 12:
        return str(value)
    return f"{day} {MONTHS['ar' if lang == 'ar' else 'en'][month - 1]} {year}"


def to_arabic_digits(text: str) -> str:
    return text.translate(_ARABIC_DIGITS)


def two_digits(n: int) -> str:
    return f"{n:02d}"
