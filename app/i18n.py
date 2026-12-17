"""Every user-facing string, English and Egyptian Arabic side by side.

English is the primary language (the judges read English); Arabic is the
alternative. Nothing in the UI is hardcoded in one language: the app calls
``t("key", lang)`` and this file is the only place text lives, so adding a
third language means adding a column here and one entry in LANGUAGES.

Damage class names (D00-LongitudinalCrack, D40-Pothole, ...) are model output
and are never translated; they come from the detector, not from this file.
"""

from __future__ import annotations

import re
from typing import Any

LANGUAGES: dict[str, str] = {"en": "English", "ar": "العربية"}
# The two labels of the EN / عربي switch. Each language names itself, so these
# words are the same whichever language the page is in, which is why they are
# not part of STRINGS (whose Arabic must differ from its English).
SWITCH_LABELS: dict[str, str] = {"en": "EN", "ar": "عربي"}
DEFAULT_LANGUAGE = "en"
RTL_LANGUAGES = {"ar"}

# Prefixes whose Arabic counted nouns deliberately drop the numeral
# ("حفرة" for one, "حفرتين" for two). The placeholder test skips them.
NUMERAL_FREE_PREFIXES = ("family.",)

STRINGS: dict[str, dict[str, str]] = {
    # --- shell ----------------------------------------------------------
    "app.name": {"en": "Matab", "ar": "مطب"},
    "sidebar.tagline": {
        "en": "Road damage from a photo, reported with a location.",
        "ar": "صوّر الضرر اللي في الطريق، وإحنا نحدده ونحفظ مكانه في بلاغ.",
    },
    "sidebar.language": {"en": "Language", "ar": "اللغة"},
    "footer.note": {
        "en": "Detection: YOLOv8s trained on RDD2022. The location is picked on the map.",
        "ar": "الكشف بموديل YOLOv8s مدرّب على RDD2022. المكان بيتحدد على الخريطة.",
    },
    "common.page": {"en": "Page", "ar": "الصفحة"},
    "common.yes": {"en": "Yes", "ar": "أيوه"},
    "common.no": {"en": "No", "ar": "لا"},
    "common.unknown_damage": {"en": "unknown", "ar": "غير معروف"},
    "common.under_one": {"en": "less than 1", "ar": "أقل من 1"},
    "nav.report": {"en": "Report damage", "ar": "بلّغ عن ضرر"},
    "nav.specialists": {"en": "Specialists", "ar": "لوحة المختصين"},
    "brand.sub": {"en": "Road damage reports", "ar": "بلاغات أضرار الطرق"},
    # --- hero and section headings --------------------------------------
    "hero.eyebrow": {"en": "Matab · Road damage reports", "ar": "مطب · بلاغات أضرار الطرق"},
    "hero.step1.title": {"en": "Photograph the road", "ar": "صوّر الطريق"},
    "hero.step1.body": {
        "en": "Any phone photo of the damage, close enough to see it.",
        "ar": "أي صورة بالموبايل للضرر، قريبة كفاية إنه يبان.",
    },
    "hero.step2.title": {"en": "Mark the spot", "ar": "حدّد المكان"},
    "hero.step2.body": {
        "en": "Tap the damage on the map. No coordinates to type.",
        "ar": "دوس على مكان الضرر على الخريطة. مفيش أرقام هتكتبها.",
    },
    "hero.step3.title": {"en": "Send it", "ar": "ابعت البلاغ"},
    "hero.step3.body": {
        "en": "The report lands on the specialists' map, checked for a possible duplicate.",
        "ar": "البلاغ بيظهر على خريطة المختصين، ومعه تنبيه لو فيه بلاغ قريب بنفس النوع.",
    },
    # --- citizen page ---------------------------------------------------
    "report.title": {"en": "Report road damage", "ar": "بلّغ عن ضرر في الطريق"},
    "report.subtitle": {
        "en": "Upload a photo of the road, tap the spot on the map, and send it. No account, no sign-in.",
        "ar": "بلّغ عن ضرر في الطريق بصورة. مفيش تسجيل ولا حساب — صوّر، حدّد المكان، وابعت.",
    },
    "report.storage_warning": {
        "en": "Storage is not ready, so the result will still show but the report will not be saved. Reason: {problem}",
        "ar": "التخزين مش جاهز، فهنعرض النتيجة بس مش هنحفظ البلاغ. السبب: {problem}",
    },
    "report.uploader": {"en": "Road photo (JPG or PNG)", "ar": "صورة الطريق (JPG أو PNG)"},
    "upload.title": {"en": "Add a road photo", "ar": "ضيف صورة للطريق"},
    "upload.hint": {"en": "JPG or PNG, one photo per report", "ar": "JPG أو PNG، صورة واحدة لكل بلاغ"},
    "upload.empty_title": {"en": "Nothing uploaded yet", "ar": "لسه مرفعتش صورة"},
    "upload.empty_body": {
        "en": "Pick a photo of the damage, then mark the spot on the map. One photo per report.",
        "ar": "اختار صورة للضرر، وبعدها حدّد المكان على الخريطة. صورة واحدة لكل بلاغ.",
    },
    "upload.too_large": {
        "en": "That photo is bigger than {limit} MB, so it was not sent. Please pick a smaller one (most phone cameras can save a smaller copy).",
        "ar": "الصورة أكبر من {limit} ميجا، فمش هتتبعت. اختار صورة أصغر (أغلب كاميرات الموبايل بتقدر تحفظ نسخة أصغر).",
    },
    "report.empty_hint": {
        "en": "Upload a road photo and we will tell you what we find.",
        "ar": "ارفع صورة للطريق، وهنقولك لقينا فيها إيه.",
    },
    "report.spinner": {
        "en": "Looking for damage in the photo... the first photo takes a little longer.",
        "ar": "بندوّر على الضرر في الصورة… أول صورة بتاخد وقت أطول شوية.",
    },
    "report.annotated_caption": {
        "en": "Photo with the detected damage",
        "ar": "الصورة بعد ما حددنا الضرر",
    },
    "report.original_caption": {"en": "Your photo", "ar": "الصورة اللي رفعتها"},
    "report.table.no": {"en": "No.", "ar": "رقم"},
    "result.title": {"en": "Result", "ar": "النتيجة"},
    "result.verdict_label": {"en": "Detector output", "ar": "نتيجة الكشف"},
    "result.count": {"en": "{n} detections", "ar": "{n} اكتشاف"},
    "result.best": {"en": "top confidence {value}%", "ar": "أعلى ثقة {value}%"},
    "report.table.type": {"en": "Damage type", "ar": "نوع الضرر"},
    "report.table.confidence": {"en": "Confidence", "ar": "الثقة"},
    "report.table.box": {"en": "Box in image (px)", "ar": "مكانه في الصورة (بكسل)"},
    "report.table.where": {"en": "Where in the photo", "ar": "مكانه في الصورة"},
    "result.technical": {
        "en": "Technical details (raw model output)",
        "ar": "تفاصيل فنية (نتيجة الموديل زي ما هي)",
    },
    "report.no_detection_table": {
        "en": "No damage was detected in this photo, so there is no table.",
        "ar": "مفيش ضرر اتكشف في الصورة دي، فمفيش جدول.",
    },
    "report.location_title": {"en": "Where is the damage?", "ar": "مكان الضرر"},
    "report.location_hint": {
        "en": "Tap the spot on the map where the damage is. That tap is how the report gets its location.",
        "ar": "دوس على مكان الضرر على الخريطة. الدوسة دي هي اللي بتحدد مكان البلاغ.",
    },
    "report.pick_hint": {
        "en": "The pin stays where you tapped. Tap again to move it.",
        "ar": "الدبوس بيفضل مكان ما دوست. دوس تاني لو عايز تغيّره.",
    },
    "geo.button": {"en": "Use my location", "ar": "استخدم موقعي"},
    "geo.hint": {
        "en": "The browser will ask for permission. You can also tap the map.",
        "ar": "المتصفح هيسألك على الإذن. وينفع كمان تدوس على الخريطة.",
    },
    "geo.set": {
        "en": "Location taken from your device, accurate to about {metres} m. Tap the map to adjust it.",
        "ar": "المكان اتاخد من جهازك، بدقة حوالي {metres} متر. دوس على الخريطة لو عايز تعدّله.",
    },
    "geo.error.denied": {
        "en": "Your browser did not allow location access. Tap the map to set the location.",
        "ar": "المتصفح مش سامح بالوصول للمكان. دوس على الخريطة عشان تحدد المكان.",
    },
    "geo.error.unavailable": {
        "en": "The browser could not get a location fix. Tap the map to set the location.",
        "ar": "المتصفح مقدرش يجيب مكانك. دوس على الخريطة عشان تحدد المكان.",
    },
    "geo.error.timeout": {
        "en": "Getting the location took too long. Tap the map to set the location.",
        "ar": "جلب المكان خد وقت طويل. دوس على الخريطة عشان تحدد المكان.",
    },
    "geo.error.unsupported": {
        "en": "This browser does not offer a location. Tap the map to set the location.",
        "ar": "المتصفح ده مش بيدعم تحديد المكان. دوس على الخريطة عشان تحدد المكان.",
    },
    "report.comment_label": {
        "en": "Anything the specialist should know? (optional)",
        "ar": "في حاجة المختص لازم يعرفها؟ (اختياري)",
    },
    "report.comment_placeholder": {
        "en": "How bad is it? In a driving lane, next to a school, getting worse?",
        "ar": "الضرر قد إيه؟ في حارة العربية، ولا جنب مدرسة، ولا بيتدهور؟",
    },
    "report.pick_required_hint": {
        "en": "Tap the map above to set the location before you send.",
        "ar": "دوس على الخريطة اللي فوق عشان تحدد المكان قبل ما تبعت.",
    },
    "report.location_required": {
        "en": "The report needs a location: tap the spot on the map where the damage is, then send.",
        "ar": "البلاغ محتاج مكان: دوس على مكان الضرر على الخريطة، وبعدين ابعت.",
    },
    "report.lat_label": {"en": "Latitude", "ar": "خط العرض (latitude)"},
    "report.lon_label": {"en": "Longitude", "ar": "خط الطول (longitude)"},
    "report.location_example": {
        "en": "Cairo example: 30.0444 and 31.2357. Arabic-Indic digits like ٣٠٫٠٤ work too.",
        "ar": "مثال من القاهرة: 30.0444 و31.2357. وينفع كمان تكتب بالأرقام العربية زي ٣٠٫٠٤.",
    },
    "report.location_howto": {
        "en": "Drag and zoom the map first if the street is hard to find.",
        "ar": "اسحب الخريطة وكبّرها الأول لو الشارع مش سهل تلاقيه.",
    },
    "report.submit": {"en": "Report", "ar": "بلّغ"},
    "report.saved": {"en": "Report saved.", "ar": "البلاغ اتحفظ."},
    "report.number_label": {"en": "Report number", "ar": "رقم البلاغ"},
    "report.keep_number": {
        "en": "Keep this number. It is how you and the specialists find the report.",
        "ar": "احتفظ بالرقم ده. بيه انت والمختصين تلاقوا البلاغ.",
    },
    "report.saved_at": {
        "en": "Recorded at {time} Cairo time",
        "ar": "وقت التسجيل: {time} بتوقيت القاهرة",
    },
    "report.thanks": {
        "en": "Thank you. Your report is saved and the specialists will see it.",
        "ar": "شكراً لبلاغك. تم تسجيل البلاغ والمختصين هيشوفوه.",
    },
    "report.save_failed": {
        "en": "We could not save the report: {problem}",
        "ar": "مقدرناش نحفظ البلاغ: {problem}",
    },
    "report.duplicate_warning": {
        "en": "There is a report {distance} m away with the same damage type (report {id}). Is it the same defect or a new one? Both reports are kept for review; nothing is deleted or merged automatically.",
        "ar": "فيه بلاغ تاني على بعد {distance} متر من المكان ده وبنفس نوع الضرر (بلاغ {id}). ده نفس الضرر ولا ضرر جديد؟ سايبين البلاغين زي ما هما للمراجعة، ومش بنحذف ولا بندمج حاجة أوتوماتيك.",
    },
    "report.dup.nearby": {"en": "Nearby report", "ar": "بلاغ قريب"},
    "report.dup.distance": {"en": "Distance (m)", "ar": "المسافة (متر)"},
    "report.dup.same_type": {"en": "Same type", "ar": "نفس النوع"},
    "report.dup.recorded": {"en": "Recorded", "ar": "تاريخه"},
    "report.no_duplicate": {
        "en": "No nearby report has the same damage type. Saved as a new report.",
        "ar": "مفيش بلاغ قريب بنفس نوع الضرر. البلاغ اتحفظ كبلاغ جديد.",
    },
    "report.new": {"en": "New report", "ar": "بلاغ جديد"},
    # --- specialists page -----------------------------------------------
    "spec.gate_title": {"en": "Access code needed", "ar": "محتاج كود الدخول"},
    "spec.gate_hint": {
        "en": "This page is for the road-maintenance team. Enter the access code to see the reports.",
        "ar": "الصفحة دي لفريق صيانة الطرق. اكتب كود الدخول عشان تشوف البلاغات.",
    },
    "spec.gate_label": {"en": "Access code", "ar": "كود الدخول"},
    "spec.gate_button": {"en": "Open the map", "ar": "افتح الخريطة"},
    "spec.gate_wrong": {
        "en": "That code is not right. Try again.",
        "ar": "الكود مش صح. جرّب تاني.",
    },
    "spec.title": {"en": "Specialists", "ar": "لوحة المختصين"},
    "spec.load_error": {
        "en": "We could not read the saved reports: {problem}",
        "ar": "مقدرناش نقرا البلاغات: {problem}",
    },
    "spec.empty": {
        "en": "No reports saved yet. A new report shows up here on the map right away.",
        "ar": "لسه مفيش بلاغات محفوظة. أي بلاغ جديد هيظهر هنا على الخريطة على طول.",
    },
    "spec.metric.total": {"en": "Reports", "ar": "عدد البلاغات"},
    "spec.metric.duplicates": {"en": "Possible duplicates", "ar": "تكرار محتمل"},
    "spec.metric.latest": {"en": "Latest report", "ar": "آخر بلاغ"},
    "spec.eyebrow": {"en": "Specialists view", "ar": "شاشة المختصين"},
    "spec.lede": {
        "en": "Every report the public has filed, on one map. Nearby reports of the same damage type are flagged for a human decision; nothing is merged or deleted automatically.",
        "ar": "كل بلاغات المواطنين على خريطة واحدة. أي بلاغين قريبين من بعض وبنفس نوع الضرر بيتحط عليهم علامة عشان حد يراجعهم، ومفيش دمج ولا حذف أوتوماتيك.",
    },
    "spec.metric.today": {"en": "Reports today", "ar": "بلاغات النهارده"},
    "spec.breakdown_title": {"en": "Reports by damage type", "ar": "البلاغات حسب نوع الضرر"},
    "spec.breakdown_side": {"en": "{n} reports", "ar": "{n} بلاغ"},
    "spec.breakdown_note": {
        "en": "A report can list more than one damage type, so these add up to more than the number of reports.",
        "ar": "البلاغ الواحد ممكن يكون فيه أكتر من نوع ضرر، فالمجموع هنا بيزيد عن عدد البلاغات.",
    },
    "spec.breakdown_empty": {
        "en": "No damage type has been recorded yet.",
        "ar": "لسه مفيش أنواع ضرر اتسجلت.",
    },
    "spec.map_side": {
        "en": "Tap a pin for the photo and the details",
        "ar": "دوس على أي علامة تشوف الصورة والتفاصيل",
    },
    "spec.empty_title": {"en": "No reports yet", "ar": "لسه مفيش بلاغات"},
    "spec.empty_body": {
        "en": "As soon as someone reports damage it appears on this map. Nothing is waiting for review right now.",
        "ar": "أول ما حد يبلّغ عن ضرر هيظهر هنا على الخريطة. مفيش حاجة مستنية مراجعة دلوقتي.",
    },
    "spec.empty_cta": {"en": "Open the report page", "ar": "افتح صفحة البلاغ"},
    "spec.map_title": {"en": "Report map", "ar": "خريطة البلاغات"},
    "spec.demo_note": {
        "en": "Demo data: these reports are kept in a file inside the app, so they are cleared when it restarts.",
        "ar": "بيانات تجريبية: البلاغات دي متخزنة في ملف جوه التطبيق، فبتتمسح لما يعيد التشغيل.",
    },
    "spec.storage_note": {
        "en": "SQLite storage is local: reports survive closing and reopening the app on your machine. On the hosted demo, a server restart starts from an empty disk.",
        "ar": "التخزين هنا SQLite على الجهاز: البلاغات بتفضل موجودة لو قفلت التطبيق وفتحته تاني. أما في النسخة المنشورة على النت، أي إعادة تشغيل للسيرفر بتبدأ من قرص فاضي.",
    },
    "spec.table_title": {"en": "All reports", "ar": "كل البلاغات"},
    "spec.table.id": {"en": "Report ID", "ar": "رقم البلاغ"},
    "spec.table.date": {"en": "Date (Cairo)", "ar": "التاريخ (القاهرة)"},
    "spec.table.type": {"en": "Damage type", "ar": "نوع الضرر"},
    "spec.table.location": {"en": "Location", "ar": "الموقع"},
    "spec.table.duplicate": {"en": "Duplicate", "ar": "تكرار"},
    "spec.table.comment": {"en": "Citizen note", "ar": "ملاحظة المواطن"},
    # --- defects (grouping, lifecycle, priority) ------------------------
    "defects.title": {"en": "Defects to fix", "ar": "عيوب محتاجة إصلاح"},
    "defects.note": {
        "en": (
            "A defect is one physical problem: ten photos of the same pothole are ten reports "
            "and one defect. Reports are grouped by damage type and a 25 m radius, then ranked "
            "by what the defect costs: the damage type, how many people reported it, how long it "
            "has been open, its status, the class of the road it is on and how many schools, "
            "hospitals or clinics are within 300 m of it. The last two come from OpenStreetMap, "
            "because there is no traffic feed. The ranking is a documented MVP rule, not a "
            "measured model."
        ),
        "ar": (
            "العيب هو المشكلة نفسها على الأرض: عشر صور لنفس الحفرة = عشرة بلاغات وعيب واحد. "
            "البلاغات بتتجمع بنفس نوع الضرر وفي نطاق ٢٥ متر، وبعدين بتترتب حسب اللي العيب "
            "بيكلّفه: نوع الضرر، وعدد اللي بلّغوا، ومدة ما هو مفتوح، وحالته، ونوع الطريق اللي "
            "هو عليه، وعدد المدارس والمستشفيات والعيادات اللي في نطاق ٣٠٠ متر. الاتنين "
            "الأخيرين من OpenStreetMap، لأن مفيش بيانات مرور. الترتيب ده قاعدة موثقة للنسخة "
            "الأولى، مش موديل متقاس."
        ),
    },
    "defects.empty": {
        "en": "No defect yet. A report whose photo shows a known damage type becomes a defect.",
        "ar": "لسه مفيش عيوب. أي بلاغ صورته فيها نوع ضرر معروف بيتحول لعيب.",
    },
    "defects.col.rank": {"en": "Rank", "ar": "الترتيب"},
    "defects.col.type": {"en": "Damage", "ar": "نوع الضرر"},
    "defects.col.reports": {"en": "Reports", "ar": "بلاغات"},
    "defects.col.status": {"en": "Status", "ar": "الحالة"},
    "defects.col.priority": {"en": "Priority", "ar": "الأولوية"},
    "defects.col.age": {"en": "Open for", "ar": "مفتوح من"},
    "defects.col.road": {"en": "Road class", "ar": "نوع الطريق"},
    "defects.col.people": {"en": "Sensitive sites nearby", "ar": "أماكن حساسة قريبة"},
    "defects.col.citizen_check": {"en": "Citizen check", "ar": "تأكيد المواطن"},
    "defects.family.D00": {"en": "Longitudinal crack", "ar": "شرخ طولي"},
    "defects.family.D10": {"en": "Transverse crack", "ar": "شرخ عرضي"},
    "defects.family.D20": {"en": "Alligator crack", "ar": "شرخ تمساحي"},
    "defects.family.D40": {"en": "Pothole", "ar": "حفرة"},
    "defects.family.unknown": {"en": "Unknown damage", "ar": "ضرر غير معروف"},
    "defects.status.new": {"en": "New", "ar": "جديد"},
    "defects.status.verified": {"en": "Verified", "ar": "اتأكد"},
    "defects.status.assigned": {"en": "Assigned to maintenance", "ar": "اتسند للصيانة"},
    "defects.status.fixed": {"en": "Fixed", "ar": "اتصلح"},
    "defects.status.confirmed": {"en": "Fix confirmed", "ar": "اتأكد الإصلاح"},
    "defects.status.rejected": {"en": "Rejected", "ar": "مرفوض"},
    "defects.check.confirmed": {"en": "Confirmed fixed", "ar": "أكد إنه اتصلح"},
    "defects.check.disputed": {"en": "Still broken", "ar": "لسه بايظ"},
    "defects.check.none": {"en": "Not checked yet", "ar": "لسه ماتأكدش"},
    "defects.check.line": {
        "en": "Citizen check: {answer} · report {number} · {at}",
        "ar": "تأكيد المواطن: {answer} · البلاغ {number} · {at}",
    },
    "defects.check.hint": {
        "en": "The person who reported it is asked on the tracking page once a "
        "repair is marked fixed. No answer means unconfirmed, not fixed.",
        "ar": "اللي بلّغ بيسأله في صفحة تتبع البلاغ بعد ما الإصلاح يتسجل. "
        "مفيش رد معناه مش متأكد، مش إنه اتصلح.",
    },
    "defects.col.credibility": {"en": "Credibility", "ar": "مصداقية البلاغ"},
    "defects.cred.clear": {"en": "Clear", "ar": "سليم"},
    "defects.cred.check": {"en": "Worth a look", "ar": "محتاج نظرة"},
    "defects.cred.high": {"en": "Check first", "ar": "راجعه الأول"},
    "defects.cred.none": {"en": "Not scored", "ar": "لسه ماتقيّمش"},
    "defects.cred.none_hint": {
        "en": "Saved before this check existed, so nothing was looked at.",
        "ar": "اتحفظ قبل ما الفحص ده يبقى موجود، فمفيش حاجة اتفحصت.",
    },
    "defects.cred.line": {
        "en": "Credibility: {level} · report {number} · {reasons}",
        "ar": "مصداقية البلاغ: {level} · البلاغ {number} · {reasons}",
    },
    "defects.cred.clean_reasons": {
        "en": "nothing unusual in the photo, the sender, the place or the note",
        "ar": "مفيش حاجة غريبة في الصورة ولا في اللي بعت ولا في المكان ولا في التعليق",
    },
    "defects.cred.hint": {
        "en": "A flag is a question, not a verdict: the citizen still gets a "
        "report number, the report stays on the board, and a specialist decides.",
        "ar": "الإشارة دي سؤال مش حكم: المواطن بياخد رقم بلاغ في كل الأحوال، "
        "والبلاغ بيفضل على اللوحة، والقرار للمختص.",
    },
    "defects.cred.unchecked_road": {
        "en": "the road at the spot was not checked (OpenStreetMap did not answer)",
        "ar": "الطريق اللي في المكان ماتفحصش (OpenStreetMap ما ردّش)",
    },
    "cred.signal.photo_reuse": {
        "en": "the same photo was already sent as report {number} for a place {km} km away",
        "ar": "نفس الصورة اتبعتت قبل كده في البلاغ {number} لمكان بعيد {km} كم",
    },
    "cred.signal.burst": {
        "en": "{count} reports from one device within {minutes} minutes",
        "ar": "{count} بلاغات من نفس الجهاز في {minutes} دقيقة",
    },
    "cred.signal.off_road": {
        "en": "OpenStreetMap shows no road at the marked spot",
        "ar": "OpenStreetMap مبيوريش طريق في المكان اللي اتحدد",
    },
    "cred.signal.far_away": {
        "en": "the marked spot is outside Egypt, the area this app covers",
        "ar": "المكان اللي اتحدد برّه مصر، وهي المنطقة الوحيدة اللي التطبيق بيغطيها",
    },
    "cred.signal.note": {
        "en": "the note says {said}, the photo shows {found}",
        "ar": "التعليق بيقول {said} والصورة بتوضح {found}",
    },
    "cred.signal.note_clean": {
        "en": "the note says the road is fine, the photo shows {found}",
        "ar": "التعليق بيقول إن الطريق سليم والصورة بتوضح {found}",
    },
    "cred.said.crack": {"en": "a crack", "ar": "شرخ"},
    "cred.said.none": {"en": "no damage", "ar": "مفيش ضرر"},
    "defects.age_days": {"en": "{n} days", "ar": "{n} يوم"},
    "defects.road.motorway": {"en": "Motorway", "ar": "طريق سريع"},
    "defects.road.trunk": {"en": "Trunk road", "ar": "طريق رئيسي سريع"},
    "defects.road.primary": {"en": "Primary road", "ar": "شارع رئيسي"},
    "defects.road.secondary": {"en": "Secondary road", "ar": "شارع ثانوي"},
    "defects.road.tertiary": {"en": "Tertiary road", "ar": "شارع فرعي"},
    "defects.road.unclassified": {"en": "Unclassified road", "ar": "طريق غير مصنّف"},
    "defects.road.residential": {"en": "Residential street", "ar": "شارع سكني"},
    "defects.road.living_street": {"en": "Living street", "ar": "شارع سكني هادي"},
    "defects.road.service": {"en": "Service road", "ar": "طريق خدمة"},
    "defects.road.unknown": {"en": "Not identified", "ar": "مش متحدد"},
    "defects.people.nearby": {"en": "{n} within 300 m", "ar": "{n} في نطاق ٣٠٠ متر"},
    "defects.people.unknown": {"en": "Not counted", "ar": "مش متحسب"},
    "defects.exposure.source": {
        "en": (
            "Road class and the schools, hospitals and clinics nearby come from OpenStreetMap: "
            "the road class at the point, and every such place within 300 m. The class stands in "
            "for traffic, which nobody publishes for these roads. Each defect keeps its answer, "
            "so the ranking does not change when the map service is down."
        ),
        "ar": (
            "نوع الطريق والمدارس والمستشفيات والعيادات القريبة كلها من OpenStreetMap: نوع "
            "الطريق عند النقطة، وكل مكان من دول في نطاق ٣٠٠ متر. نوع الطريق بديل عن كثافة "
            "المرور، لأن مفيش حد بينشر الأرقام دي للطرق دي. كل عيب محتفظ بإجابته، فالترتيب "
            "مش بيتغير لما خدمة الخرايط توقع."
        ),
    },
    "defects.exposure.no_road": {
        "en": (
            "No road identified for {n} of these defects, so the road factor stays at the "
            "neutral ×1.0 for them."
        ),
        "ar": (
            "الطريق مش متحدد لـ{n} من العيوب دي، فمعامل الطريق عندهم فاضل محايد ×1.0."
        ),
    },
    "defects.exposure.no_people": {
        "en": (
            "The schools, hospitals and clinics nearby could not be looked up for {n} of these "
            "defects just now, so that factor stays at the neutral ×1.0 for them."
        ),
        "ar": (
            "مقدرناش نشوف المدارس والمستشفيات والعيادات القريبة لـ{n} من العيوب دي دلوقتي، "
            "فالمعامل ده فاضل محايد ×1.0 عندهم."
        ),
    },
    "defects.priority.severity": {"en": "Damage type", "ar": "نوع الضرر"},
    "defects.priority.reports": {"en": "Reports", "ar": "عدد البلاغات"},
    "defects.priority.age": {"en": "Open for", "ar": "مدة الفتح"},
    "defects.priority.status": {"en": "Status", "ar": "الحالة"},
    "defects.priority.road": {"en": "Road class", "ar": "نوع الطريق"},
    "defects.priority.people": {"en": "Nearby sensitive sites", "ar": "أماكن حساسة قريبة"},
    "defects.priority.line": {
        "en": "Priority {score} = {components}",
        "ar": "الأولوية {score} = {components}",
    },
    "defects.action.next": {"en": "Move to", "ar": "غيّر الحالة لـ"},
    "defects.action.note": {"en": "Note (optional)", "ar": "ملاحظة (اختياري)"},
    "defects.action.evidence": {
        "en": "After photo (needed to mark it fixed)",
        "ar": "صورة بعد الإصلاح (مطلوبة عشان يتسجل إنه اتصلح)",
    },
    "defects.action.submit": {"en": "Save this move", "ar": "سجّل التغيير"},
    "defects.action.done": {"en": "Saved: {status}", "ar": "اتسجل: {status}"},
    "defects.action.no_moves": {
        "en": "This defect is closed; no further moves.",
        "ar": "العيب ده مقفول، مفيش تغييرات تانية.",
    },
    "defects.action.history": {"en": "History", "ar": "السجل"},
    "defects.history.line": {
        "en": "{at} · {source} → {target}",
        "ar": "{at} · من {source} لـ {target}",
    },
    "defects.error.not_allowed": {
        "en": "That move is not allowed from the current status.",
        "ar": "التغيير ده مش مسموح من الحالة الحالية.",
    },
    "defects.error.evidence_required": {
        "en": "Attach the after photo first.",
        "ar": "ارفع صورة بعد الإصلاح الأول.",
    },
    "defects.error.same_status": {
        "en": "It is already in that status.",
        "ar": "هو أصلًا في الحالة دي.",
    },
    "defects.error.unknown_status": {"en": "Unknown status.", "ar": "حالة غير معروفة."},
    "spec.channels_expander": {
        "en": "Specialist notifications: what is on right now?",
        "ar": "إشعارات المختصين — إيه اللي شغّال دلوقتي؟",
    },
    "spec.channels_caption": {
        "en": "Channels and contacts are set in config.py; tokens and the email password come from .streamlit/secrets.toml. Default: the specialists' dashboard only, with no setup.",
        "ar": "أي قناة أو إيميل بيتظبط من config.py، والتوكنات وباسورد الإيميل من .streamlit/secrets.toml. ولو مظبطتش حاجة، البلاغات بتظهر على لوحة المختصين وبس.",
    },
    "spec.channels.channel": {"en": "Channel", "ar": "القناة"},
    "spec.channels.on": {"en": "On", "ar": "شغالة"},
    "spec.channels.ready": {"en": "Ready", "ar": "جاهزة"},
    "spec.channels.note": {"en": "Note", "ar": "ملاحظة"},
    # --- channels -------------------------------------------------------
    "channel.dashboard": {"en": "Dashboard", "ar": "لوحة المختصين"},
    "channel.telegram": {"en": "Telegram", "ar": "تيليجرام"},
    "channel.email": {"en": "Email", "ar": "إيميل"},
    "channel.problem.off": {"en": "Off", "ar": "مقفول"},
    "channel.problem.missing_token": {
        "en": "On, but the bot token is missing",
        "ar": "شغّال بس التوكن بتاع البوت ناقص",
    },
    "channel.problem.missing_chat": {
        "en": "On, but no chat id",
        "ar": "شغّال بس مفيش رقم المحادثة (chat id)",
    },
    "channel.problem.missing_smtp": {
        "en": "On, but the SMTP settings are missing",
        "ar": "شغّال بس بيانات SMTP ناقصة",
    },
    "channel.problem.missing_recipient": {
        "en": "On, but no specialist email address",
        "ar": "شغّال بس مفيش إيميل للمختص",
    },
    "channel.problem.ready": {"en": "Ready", "ar": "تمام"},
    # --- errors ---------------------------------------------------------
    "error.latitude.missing": {"en": "Enter the latitude.", "ar": "اكتب خط العرض (latitude)."},
    "error.latitude.not_number": {
        "en": "Latitude must be a number, like 30.0444.",
        "ar": "خط العرض لازم يكون رقم زي 30.0444.",
    },
    "error.latitude.out_of_range": {
        "en": "Latitude must be between -90 and 90.",
        "ar": "خط العرض لازم يكون بين -90 و 90.",
    },
    "error.longitude.missing": {"en": "Enter the longitude.", "ar": "اكتب خط الطول (longitude)."},
    "error.longitude.not_number": {
        "en": "Longitude must be a number, like 31.2357.",
        "ar": "خط الطول لازم يكون رقم زي 31.2357.",
    },
    "error.longitude.out_of_range": {
        "en": "Longitude must be between -180 and 180.",
        "ar": "خط الطول لازم يكون بين -180 و 180.",
    },
    "error.image": {
        "en": "That file is not a readable JPEG or PNG image. Try another photo.",
        "ar": "الملف ده مش صورة JPEG أو PNG مقروءة. جرّب صورة تانية من الموبايل أو الكاميرا.",
    },
    "error.model": {
        "en": "The detector could not start on this server. That is a setup problem on our side, not a problem with your photo. Please try again in a few minutes.",
        "ar": "الكشف مش قادر يشتغل على السيرفر دلوقتي. المشكلة عندنا إحنا مش في صورتك، فجرّب تاني بعد شوية.",
    },
    "error.model_download": {
        "en": "We could not download the detection model. Try again shortly, or download the weights into models/ by hand. ({problem})",
        "ar": "مقدرناش ننزّل موديل الكشف. جرّب تاني بعد شوية، أو نزّله بإيدك في مجلد models/. ({problem})",
    },
    "error.detection": {
        "en": "Something went wrong during detection: {problem}",
        "ar": "حصلت مشكلة وإحنا بندوّر على الضرر: {problem}",
    },
    "error.storage_missing": {
        "en": "database.py is not in the repo.",
        "ar": "database.py مش موجود في الريبو.",
    },
    # --- notifications --------------------------------------------------
    "notify.dashboard_detail": {
        "en": "The report is on the specialists' map.",
        "ar": "البلاغ ظاهر على خريطة المختصين.",
    },
    "notify.summary_prefix": {"en": "Notified", "ar": "الإشعار"},
    "notify.summary_prepared": {"en": "Prepared", "ar": "اتجهّز"},
    "notify.off": {"en": "Off in config.py.", "ar": "مقفول في config.py."},
    "notify.sent_chats": {
        "en": "Sent to {count} chat(s).",
        "ar": "اتبعت لـ {count} محادثة.",
    },
    "notify.sent_chats_partial": {
        "en": "Sent to {count}; failed: {problems}",
        "ar": "اتبعت لـ {count}، وفشل: {problems}",
    },
    "notify.no_chat": {"en": "No chat id.", "ar": "مفيش chat id."},
    "notify.sent_recipients": {
        "en": "Sent to {count} recipient(s).",
        "ar": "اتبعت لـ {count} مستلم.",
    },
    "notify.sent_recipients_partial": {
        "en": "Sent to {count}; failed: {problems}",
        "ar": "اتبعت لـ {count}، وفشل: {problems}",
    },
    "notify.no_recipient": {"en": "No recipient.", "ar": "مفيش مستلم."},
    "notify.unexpected": {"en": "Unexpected error: {problem}", "ar": "حصل خطأ غير متوقع: {problem}"},
    "notify.unexpected_label": {"en": "Notifications", "ar": "الإشعارات"},
    "map.layer.imagery": {"en": "Satellite", "ar": "صور الأقمار الصناعية"},
    "map.layer.street": {"en": "Street map", "ar": "خريطة الشوارع"},
    "notify.msg_types": {
        "en": "Damage types: {items}",
        "ar": "أنواع الضرر: {items}",
    },
    "notify.msg_link": {
        "en": "Specialists page: {url}",
        "ar": "صفحة المختصين: {url}",
    },
    "notify.spec.title": {
        "en": "Notification prepared for {count} specialists",
        "ar": "الإشعار اتجهّز لـ {count} مختص",
    },
    "notify.spec.title_one": {
        "en": "Notification prepared for one specialist",
        "ar": "الإشعار اتجهّز لمختص واحد",
    },
    "notify.spec.none": {
        "en": "No specialist contacts are set yet, so the notice has nowhere to go.",
        "ar": "مفيش مختصين متسجلين لسه، فالإشعار مالوش مستلم.",
    },
    "notify.spec.recipients": {
        "en": "To: {names}",
        "ar": "المستلمين: {names}",
    },
    "notify.spec.smtp": {
        "en": "Mail server configured",
        "ar": "سيرفر البريد متظبط",
    },
    "notify.spec.simulation": {
        "en": "Simulation mode, no mail server configured. Nothing leaves the app.",
        "ar": "وضع المحاكاة، مفيش سيرفر بريد متظبط. مفيش حاجة بتطلع بره التطبيق.",
    },
    "notify.spec.subject": {
        "en": "Subject: {subject}",
        "ar": "الموضوع: {subject}",
    },
    "notify.spec.body": {
        "en": "Message",
        "ar": "نص الرسالة",
    },
    "notify.spec.card_title": {
        "en": "Specialist notification",
        "ar": "إشعار المختصين",
    },
    "spec.notice_title": {
        "en": "Latest report notification",
        "ar": "إشعار آخر بلاغ",
    },
    "notify.msg_title": {"en": "New Matab report: {id}", "ar": "بلاغ جديد على مطب — رقم {id}"},
    "notify.msg_type": {"en": "Damage type: {labels}", "ar": "نوع الضرر: {labels}"},
    "notify.msg_location": {"en": "Location: {location}", "ar": "الموقع: {location}"},
    "notify.msg_time": {"en": "Recorded: {time}", "ar": "التاريخ: {time}"},
    "notify.msg_comment": {"en": "Note from the citizen: {comment}", "ar": "ملاحظة من المواطن: {comment}"},
    "notify.msg_duplicate": {
        "en": "Note: a nearby report has the same damage type and needs human review.",
        "ar": "تنبيه: فيه بلاغ قريب بنفس النوع، محتاج مراجعة بشرية.",
    },
    # --- the detection verdict sentence ---------------------------------
    "summary.found": {"en": "We found {items}", "ar": "لقينا {items}"},
    "summary.worst": {
        "en": ", worst one {position} ({confidence}% confidence).",
        "ar": "، أشدهم {position} (ثقة {confidence}%).",
    },
    "summary.only": {
        "en": ", it is {position} ({confidence}% confidence).",
        "ar": "، وهي {position} (ثقة {confidence}%).",
    },
    "summary.end": {"en": ".", "ar": "."},
    "summary.nothing": {
        "en": "No clear damage in this photo. Try a sharper photo or a different angle.",
        "ar": "مفيش ضرر واضح في الصورة دي. جرّب صورة أوضح أو من زاوية تانية.",
    },
    "list.join2": {"en": "{a} and {b}", "ar": "{a} و{b}"},
    "list.join_last": {"en": " and ", "ar": " و"},
    "list.separator": {"en": ", ", "ar": "، "},
    # --- damage families (counted nouns) --------------------------------
    "family.D00.one": {"en": "{n} longitudinal crack", "ar": "شرخ طولي"},
    "family.D00.two": {"en": "{n} longitudinal cracks", "ar": "شرخين طوليين"},
    "family.D00.few": {"en": "{n} longitudinal cracks", "ar": "{n} شروخ طولية"},
    "family.D00.many": {"en": "{n} longitudinal cracks", "ar": "{n} شرخ طولي"},
    "family.D00.other": {"en": "{n} longitudinal cracks", "ar": "{n} شرخ طولي"},
    "family.D10.one": {"en": "{n} transverse crack", "ar": "شرخ عرضي"},
    "family.D10.two": {"en": "{n} transverse cracks", "ar": "شرخين عرضيين"},
    "family.D10.few": {"en": "{n} transverse cracks", "ar": "{n} شروخ عرضية"},
    "family.D10.many": {"en": "{n} transverse cracks", "ar": "{n} شرخ عرضي"},
    "family.D10.other": {"en": "{n} transverse cracks", "ar": "{n} شرخ عرضي"},
    "family.D20.one": {"en": "{n} alligator crack", "ar": "تشقق شبكي"},
    "family.D20.two": {"en": "{n} alligator cracks", "ar": "تشققين شبكيين"},
    "family.D20.few": {"en": "{n} alligator cracks", "ar": "{n} تشققات شبكية"},
    "family.D20.many": {"en": "{n} alligator cracks", "ar": "{n} تشقق شبكي"},
    "family.D20.other": {"en": "{n} alligator cracks", "ar": "{n} تشقق شبكي"},
    "family.D40.one": {"en": "{n} pothole", "ar": "حفرة"},
    "family.D40.two": {"en": "{n} potholes", "ar": "حفرتين"},
    "family.D40.few": {"en": "{n} potholes", "ar": "{n} حفر"},
    "family.D40.many": {"en": "{n} potholes", "ar": "{n} حفرة"},
    "family.D40.other": {"en": "{n} potholes", "ar": "{n} حفرة"},
    "family.unknown.one": {"en": "{n} defect", "ar": "ضرر"},
    "family.unknown.two": {"en": "{n} defects", "ar": "ضررين"},
    "family.unknown.few": {"en": "{n} defects", "ar": "{n} أضرار"},
    "family.unknown.many": {"en": "{n} defects", "ar": "{n} ضرر"},
    "family.unknown.other": {"en": "{n} defects", "ar": "{n} ضرر"},
    # --- positions ------------------------------------------------------
    "pos.center": {"en": "in the middle of the photo", "ar": "في نص الصورة"},
    "pos.top": {"en": "in the upper part of the photo", "ar": "في أعلى الصورة"},
    "pos.bottom": {"en": "in the lower part of the photo", "ar": "في أسفل الصورة"},
    "pos.left": {"en": "on the left of the photo", "ar": "على يسار الصورة"},
    "pos.right": {"en": "on the right of the photo", "ar": "على يمين الصورة"},
    "pos.top_left": {"en": "in the upper left of the photo", "ar": "في أعلى الصورة ناحية اليسار"},
    "pos.top_right": {"en": "in the upper right of the photo", "ar": "في أعلى الصورة ناحية اليمين"},
    "pos.bottom_left": {
        "en": "in the lower left of the photo",
        "ar": "في أسفل الصورة ناحية اليسار",
    },
    "pos.bottom_right": {
        "en": "in the lower right of the photo",
        "ar": "في أسفل الصورة ناحية اليمين",
    },
    "pos.unknown": {"en": "in the photo", "ar": "في الصورة"},
    # Two-word forms for the table column, so it never needs a wide column.
    "pos.short.center": {"en": "center", "ar": "النص"},
    "pos.short.top": {"en": "top", "ar": "فوق"},
    "pos.short.bottom": {"en": "bottom", "ar": "تحت"},
    "pos.short.left": {"en": "left", "ar": "شمال"},
    "pos.short.right": {"en": "right", "ar": "يمين"},
    "pos.short.top_left": {"en": "top left", "ar": "فوق شمال"},
    "pos.short.top_right": {"en": "top right", "ar": "فوق يمين"},
    "pos.short.bottom_left": {"en": "bottom left", "ar": "تحت شمال"},
    "pos.short.bottom_right": {"en": "bottom right", "ar": "تحت يمين"},
    "pos.short.unknown": {"en": "in the photo", "ar": "في الصورة"},
    # --- damage type names (families, for the board breakdown) ----------
    "type.D00": {"en": "Longitudinal cracks", "ar": "شروخ طولية"},
    "type.D10": {"en": "Transverse cracks", "ar": "شروخ عرضية"},
    "type.D20": {"en": "Alligator cracks", "ar": "تشققات شبكية"},
    "type.D40": {"en": "Potholes", "ar": "حفر"},
    "type.unknown": {"en": "Other damage", "ar": "أضرار تانية"},
    # --- map popups -----------------------------------------------------
    "map.popup.report": {"en": "Report", "ar": "بلاغ"},
    "map.popup.type": {"en": "Damage type", "ar": "النوع"},
    "map.popup.confidence": {"en": "Confidence", "ar": "الثقة"},
    "map.popup.date": {"en": "Date", "ar": "التاريخ"},
    "map.popup.location": {"en": "Location", "ar": "الموقع"},
    "map.popup.comment": {"en": "Note from the citizen", "ar": "ملاحظة من المواطن"},
    "map.popup.duplicate": {
        "en": "Flagged as a possible duplicate",
        "ar": "متعلّم عليها كتكرار محتمل",
    },
    "map.popup.open_maps": {"en": "Open in Google Maps", "ar": "افتح في خرائط جوجل"},
    "map.tooltip": {"en": "Report {id}", "ar": "بلاغ {id}"},
    # --- citizen page: no analysis, just the next step -------------------
    "report.photo_ready": {
        "en": "Photo added. Now mark the spot on the map.",
        "ar": "الصورة اتضافت. دلوقتي حدّد المكان على الخريطة.",
    },
    "report.analysis_elsewhere": {
        "en": "The specialists see the detector's analysis of this photo in their dashboard.",
        "ar": "المختصين بيشوفوا تحليل الصورة دي في لوحتهم.",
    },
    # --- where reports are kept -----------------------------------------
    "storage.title": {"en": "Where reports are kept", "ar": "البلاغات بتتحفظ فين"},
    "storage.sqlite": {
        "en": "A file inside the app. It is cleared whenever the app restarts or wakes up.",
        "ar": "ملف جوه التطبيق. بيتمسح كل ما التطبيق يرجع يشتغل أو يصحى.",
    },
    "storage.postgres": {
        "en": "A remote database ({host}), so reports survive restarts and quiet weeks.",
        "ar": "قاعدة بيانات خارجية ({host})، فالبلاغات بتفضل موجودة بعد إعادة التشغيل وبعد أسابيع من غير استخدام.",
    },
    # --- specialists: one report, with its analysis ---------------------
    "detail.back": {"en": "Back to all reports", "ar": "رجوع لكل البلاغات"},
    "detail.title": {"en": "Report {id}", "ar": "بلاغ {id}"},
    "detail.photo": {"en": "The photo", "ar": "الصورة"},
    "detail.annotated": {
        "en": "The boxes are what the detector found.",
        "ar": "المربعات هي اللي الموديل لقاه.",
    },
    "detail.no_photo": {
        "en": "The photo is no longer available.",
        "ar": "الصورة مش متاحة دلوقتي.",
    },
    "detail.note": {"en": "Note from the citizen", "ar": "ملاحظة المواطن"},
    "detail.no_note": {"en": "No note was left.", "ar": "مفيش ملاحظة."},
    "detail.nearby": {"en": "Nearby reports", "ar": "بلاغات قريبة"},
    "detail.nearby_none": {
        "en": "No other report of the same damage type within 25 m.",
        "ar": "مفيش بلاغ تاني بنفس نوع الضرر في حدود 25 متر.",
    },
    "detail.defect": {"en": "Defect this report belongs to", "ar": "العيب اللي البلاغ ده بيتبعه"},
    "detail.no_defect": {
        "en": "This report was not grouped into a defect: no known damage type was found in it.",
        "ar": "البلاغ ده مش متجمّع في عيب: مفيش نوع ضرر معروف اتلقى فيه.",
    },
    "detail.area": {"en": "Area", "ar": "المنطقة"},
    "detail.area_line": {
        "en": "{n} reports within {radius} m of each other, {open} of them still open",
        "ar": "{n} بلاغ في حدود {radius} متر من بعض، منهم {open} لسه مفتوح",
    },
    "detail.open_report": {"en": "Open a report", "ar": "افتح بلاغ"},
    "detail.open": {"en": "Open", "ar": "افتح"},
    "detail.pick": {
        "en": "Pick a report to see its analysis, photo and history.",
        "ar": "اختار بلاغ عشان تشوف تحليله وصورته وسجله.",
    },
    # --- specialists: areas (clusters) ----------------------------------
    "area.label": {"en": "Area {n}", "ar": "منطقة {n}"},
    "report.number": {"en": "Report {label}", "ar": "بلاغ {label}"},
    "clusters.title": {"en": "Areas to work", "ar": "مناطق محتاجة شغل"},
    "clusters.note": {
        "en": "Reports within {radius} m of each other, chained into one area. One visit can close a whole cluster.",
        "ar": "بلاغات في حدود {radius} متر من بعض، متجمّعة في منطقة واحدة. زيارة واحدة تقدر تقفل مجموعة كاملة.",
    },
    "clusters.empty": {
        "en": "No area has more than one report yet.",
        "ar": "لسه مفيش منطقة فيها أكتر من بلاغ.",
    },
    "clusters.col.area": {"en": "Area", "ar": "المنطقة"},
    "clusters.col.reports": {"en": "Reports", "ar": "بلاغات"},
    "clusters.col.types": {"en": "Damage types", "ar": "أنواع الضرر"},
    "clusters.col.open": {"en": "Open defects", "ar": "عيوب مفتوحة"},
    "clusters.col.last": {"en": "Last report", "ar": "آخر بلاغ"},
    "clusters.label": {"en": "{n} reports · {radius} m", "ar": "{n} بلاغ · {radius} متر"},
    "clusters.center": {"en": "Center", "ar": "المركز"},
    "clusters.reports_here": {"en": "Reports here", "ar": "البلاغات اللي هنا"},
    "clusters.defects_here": {"en": "Defects here", "ar": "العيوب اللي هنا"},
    "clusters.no_defects": {
        "en": "No defect was recorded for these reports.",
        "ar": "مفيش عيب متسجل للبلاغات دي.",
    },
    "clusters.verify_all": {
        "en": "Verify every new defect here",
        "ar": "اتأكد من كل العيوب الجديدة هنا",
    },
    "clusters.assign_all": {
        "en": "Assign every verified defect here",
        "ar": "اسند كل العيوب اللي اتأكدت هنا",
    },
    "clusters.moved": {"en": "Moved {n} defects.", "ar": "اتغيّرت حالة {n} عيب."},
    "clusters.none_moved": {"en": "Nothing to move here.", "ar": "مفيش حاجة تتغيّر هنا."},
    # --- specialists: undo ----------------------------------------------
    "defects.action.undo": {"en": "Undo this move", "ar": "ارجّع الحركة دي"},
    "defects.action.undone": {"en": "Undone: back to {status}", "ar": "رجعناها: بقت {status}"},
    "defects.action.last_move": {
        "en": "Last move: {source} → {target} · {at}",
        "ar": "آخر حركة: {source} → {target} · {at}",
    },
    "defects.action.no_history": {"en": "No move yet.", "ar": "لسه مفيش حركة."},
    "defects.error.nothing_to_undo": {
        "en": "There is no move to undo.",
        "ar": "مفيش حركة ترجعها.",
    },
    "defects.error.undo_of_undo": {
        "en": "The last change is itself an undo, so there is nothing further to undo.",
        "ar": "آخر تغيير هو نفسه تراجع، فمفيش حاجة تانية ترجعها.",
    },
    # --- specialists: bulk import ---------------------------------------
    "import.title": {"en": "Import a batch of reports", "ar": "استيراد دفعة بلاغات"},
    "import.intro": {
        "en": "A survey or a contractor's file, in one go. Every row enters the same "
        "pipeline as a citizen's report: it is stored, grouped into a defect, counted "
        "in an area and drawn on the map. A row with a photo gets the detector run on it.",
        "ar": "ملف مسح ميداني أو ملف مقاول، مرة واحدة. كل صف بيدخل نفس مسار بلاغ "
        "المواطن: بيتخزن، ويتجمع في عيب، ويتحسب في منطقة، ويظهر على الخريطة. "
        "والصف اللي معاه صورة الموديل بيشتغل عليها.",
    },
    "import.columns": {
        "en": "Columns: latitude, longitude (both required), type, note, date, photo. "
        "Header names are read in English or Arabic, in any order, and a date without "
        "a timezone is Cairo time.",
        "ar": "الأعمدة: خط العرض وخط الطول (مطلوبين)، نوع الضرر، ملاحظة، التاريخ، "
        "الصورة. أسماء الأعمدة تتقري بالعربي أو الإنجليزي وبأي ترتيب، "
        "وأي تاريخ من غير توقيت بيتحسب بتوقيت القاهرة.",
    },
    "import.file": {"en": "Batch file (CSV or XLSX)", "ar": "ملف الدفعة (CSV أو XLSX)"},
    "import.photos": {
        "en": "Photos, named like the rows (optional)",
        "ar": "الصور، بأسماء زي الصفوف (اختياري)",
    },
    "import.preview": {"en": "Read the file", "ar": "اقرا الملف"},
    "import.confirm": {"en": "Import {n} reports", "ar": "استورد {n} بلاغ"},
    "import.preview_title": {"en": "What will be imported", "ar": "اللي هيتستورد"},
    "import.preview_side": {
        "en": "{ready} of {total} rows ready",
        "ar": "{ready} من {total} صف جاهز",
    },
    "import.note.hint": {
        "en": "Rows with a bad location or an unreadable date are skipped. A warning "
        "does not stop a row: it is imported without the photo or the type. Nothing "
        "is written until you press import.",
        "ar": "الصفوف اللي فيها مكان غلط أو تاريخ مش مفهوم بتتخطى. التنبيه مش بيمنع "
        "الصف: بيتسجل من غير الصورة أو النوع. مفيش حاجة بتتكتب قبل ما تدوس استيراد.",
    },
    "import.progress": {
        "en": "Importing {done} of {total}",
        "ar": "بيستورد {done} من {total}",
    },
    "import.photo_too_big": {
        "en": "Left out, too large for one batch: {names}",
        "ar": "اتشالت لأنها كبيرة على دفعة واحدة: {names}",
    },
    "import.ignored_columns": {
        "en": "Columns that were ignored: {names}",
        "ar": "أعمدة اتجاهلت: {names}",
    },
    "import.unmatched_photos": {
        "en": "Photos no row asked for: {names}",
        "ar": "صور مفيش صف بيطلبها: {names}",
    },
    "import.result_title": {"en": "Import result", "ar": "نتيجة الاستيراد"},
    "import.result_side": {"en": "{imported} imported", "ar": "{imported} اتسجل"},
    "import.result.counts": {
        "en": "{imported} imported, {skipped} skipped, {failed} failed.",
        "ar": "{imported} اتسجل، {skipped} اتخطى، {failed} فشل.",
    },
    "import.result.none": {
        "en": "No row in this file can be imported yet. Fix the file and read it again.",
        "ar": "مفيش صف في الملف ده ينفع يتستورد دلوقتي. صلّح الملف واقراه تاني.",
    },
    "import.result.clear": {"en": "Clear the result", "ar": "امسح النتيجة"},
    "import.col.row": {"en": "Row", "ar": "الصف"},
    "import.col.location": {"en": "Location", "ar": "الموقع"},
    "import.col.type": {"en": "Damage type", "ar": "نوع الضرر"},
    "import.col.note": {"en": "Note", "ar": "ملاحظة"},
    "import.col.date": {"en": "Date", "ar": "التاريخ"},
    "import.col.status": {"en": "Status", "ar": "الحالة"},
    "import.col.why": {"en": "Why", "ar": "السبب"},
    "import.col.report": {"en": "Report", "ar": "البلاغ"},
    "import.col.notes": {"en": "What happened", "ar": "اللي حصل"},
    "import.status.ready": {"en": "Ready", "ar": "جاهز"},
    "import.status.imported": {"en": "Imported", "ar": "اتسجل"},
    "import.status.skipped": {"en": "Skipped", "ar": "اتخطى"},
    "import.status.failed": {"en": "Failed", "ar": "فشل"},
    "import.problem.latitude_missing": {
        "en": "No latitude",
        "ar": "مفيش خط عرض",
    },
    "import.problem.latitude_not_number": {
        "en": "Latitude is not a number",
        "ar": "خط العرض مش رقم",
    },
    "import.problem.latitude_out_of_range": {
        "en": "Latitude is out of range",
        "ar": "خط العرض بره النطاق",
    },
    "import.problem.longitude_missing": {
        "en": "No longitude",
        "ar": "مفيش خط طول",
    },
    "import.problem.longitude_not_number": {
        "en": "Longitude is not a number",
        "ar": "خط الطول مش رقم",
    },
    "import.problem.longitude_out_of_range": {
        "en": "Longitude is out of range",
        "ar": "خط الطول بره النطاق",
    },
    "import.problem.date_invalid": {
        "en": "Date is not readable",
        "ar": "التاريخ مش مفهوم",
    },
    "import.warning.type_unknown": {
        "en": "Unknown damage type",
        "ar": "نوع الضرر مش معروف",
    },
    "import.warning.note_truncated": {
        "en": "Note was cut to 500 characters",
        "ar": "الملاحظة اتقصت لـ 500 حرف",
    },
    "import.warning.photo_missing": {
        "en": "Photo not uploaded",
        "ar": "الصورة مش مرفوعة",
    },
    "import.warning.photo_unreadable": {
        "en": "Photo could not be read",
        "ar": "الصورة مش مقروءة",
    },
    "import.warning.detection_failed": {
        "en": "The detector could not run",
        "ar": "الموديل مشتغلش على الصورة",
    },
    "import.warning.type_mismatch": {
        "en": "Photo shows another type",
        "ar": "الصورة بتور نوع تاني",
    },
    "import.warning.possible_duplicate": {
        "en": "Possible duplicate",
        "ar": "تكرار محتمل",
    },
    "import.error.no_file": {
        "en": "Choose a batch file first.",
        "ar": "اختار ملف الدفعة الأول.",
    },
    "import.error.empty_file": {
        "en": "The file is empty.",
        "ar": "الملف فاضي.",
    },
    "import.error.unsupported_format": {
        "en": "Only CSV and XLSX files are read.",
        "ar": "بنقرا ملفات CSV و XLSX بس.",
    },
    "import.error.unreadable": {
        "en": "The file could not be opened.",
        "ar": "الملف مش اتفتح.",
    },
    "import.error.no_rows": {
        "en": "The file has no rows under its header.",
        "ar": "الملف مفيهوش صفوف تحت العنوان.",
    },
    "import.error.missing_columns": {
        "en": "The file needs a latitude and a longitude column.",
        "ar": "الملف محتاج عمود خط عرض وعمود خط طول.",
    },
    "import.error.too_many_rows": {
        "en": "A batch is at most {n} rows. Split the file and import it in parts.",
        "ar": "أقصى دفعة {n} صف. قسّم الملف واستورده على أجزاء.",
    },
    "import.error.xlsx_unavailable": {
        "en": "Reading XLSX needs the openpyxl package. Export the sheet as CSV instead.",
        "ar": "قراية XLSX محتاجة مكتبة openpyxl. صدّر الشيت CSV واستورده.",
    },
    # --- citizen: track one report --------------------------------------
    "nav.track": {"en": "Track a report", "ar": "تابع بلاغك"},
    "track.title": {"en": "Track your report", "ar": "تابع بلاغك"},
    "track.eyebrow": {"en": "Citizen tracking", "ar": "متابعة البلاغ"},
    "track.lede": {
        "en": "Type the number you were given when you sent the report. No account, no "
        "password.",
        "ar": "اكتب الرقم اللي ظهرلك لما بعت البلاغ. مفيش حساب ولا باسورد.",
    },
    "track.number_label": {"en": "Report number", "ar": "رقم البلاغ"},
    "track.number_example": {
        "en": "Example: MTB-0007",
        "ar": "مثال: MTB-0007",
    },
    "track.button": {"en": "Show my report", "ar": "وريني بلاغي"},
    "track.invalid": {
        "en": "That does not look like a report number. Try something like MTB-0007.",
        "ar": "ده مش شكل رقم بلاغ. جرّب حاجة زي MTB-0007.",
    },
    "track.not_found": {
        "en": "There is no report with the number {number}.",
        "ar": "مفيش بلاغ بالرقم {number}.",
    },
    "track.not_found_hint": {
        "en": "Check the number on the screen that appeared after you sent the report.",
        "ar": "اتأكد من الرقم اللي كان في الشاشة اللي ظهرت بعد ما بعت البلاغ.",
    },
    "track.where_number": {
        "en": "The number is shown once the report is sent, and it never changes.",
        "ar": "الرقم بيظهر بعد ما البلاغ يتبعت، وما بيتغيّرش.",
    },
    "track.found_title": {"en": "Report {number}", "ar": "البلاغ {number}"},
    "track.status.waiting": {
        "en": "Waiting for a specialist",
        "ar": "مستني مختص",
    },
    "track.status_line": {
        "en": "Where it stands: {status}",
        "ar": "واقف فين: {status}",
    },
    "track.field.date": {"en": "Sent", "ar": "اتبعت"},
    "track.field.type": {"en": "What was found", "ar": "اللي اتلقى"},
    "track.field.place": {"en": "Place", "ar": "المكان"},
    "track.field.note": {"en": "Your note", "ar": "ملاحطتك"},
    "track.open_map": {
        "en": "Open the place on a map",
        "ar": "افتح المكان على الخريطة",
    },
    "track.history_title": {
        "en": "What happened so far",
        "ar": "اللي حصل لحد دلوقتي",
    },
    "track.col.when": {"en": "When", "ar": "امتى"},
    "track.col.move": {"en": "Change", "ar": "التغيير"},
    # --- citizen: did the repair hold? ----------------------------------
    "track.check.title": {"en": "Did the repair hold?", "ar": "الإصلاح صمد؟"},
    "track.check.body": {
        "en": "A specialist marked this defect fixed on {at}. Was the damage "
        "actually repaired? You can answer once with this report number.",
        "ar": "مختص سجّل إن العطل اتصلح يوم {at}. هل الضرر اتصلح فعلاً في "
        "الشارع؟ تقدر ترد مرة واحدة برقم البلاغ ده.",
    },
    "track.check.yes": {"en": "Yes, it is fixed", "ar": "أيوه، اتصلح"},
    "track.check.no": {"en": "No, still broken", "ar": "لأ، لسه بايظ"},
    "track.check.answered_title": {"en": "Your answer", "ar": "ردّك"},
    "track.check.answered": {
        "en": "You answered on {at}.",
        "ar": "ردّيت يوم {at}.",
    },
    "track.check.disputed_next": {
        "en": "The defect went back to the maintenance team.",
        "ar": "العطل رجع لفريق الصيانة.",
    },
    "track.check.thanks_confirmed": {
        "en": "Thanks. Recorded on {at}: fixed.",
        "ar": "شكراً. اتسجل يوم {at}: اتصلح.",
    },
    "track.check.thanks_disputed": {
        "en": "Thanks. Recorded on {at}: still broken. The defect went back to "
        "the maintenance team.",
        "ar": "شكراً. اتسجل يوم {at}: لسه بايظ. العطل رجع لفريق الصيانة.",
    },
    "track.check.error.not_marked": {
        "en": "This defect is not marked fixed, so there is nothing to confirm yet.",
        "ar": "العطل مش متسجل إنه اتصلح، فمفيش حاجة تتأكد لسه.",
    },
    "track.check.error.already_answered": {
        "en": "This report number has already answered for this defect.",
        "ar": "رقم البلاغ ده رد قبل كده على العطل ده.",
    },
    "track.check.error.unknown_answer": {
        "en": "That answer is not one of the two choices.",
        "ar": "الرد ده مش واحد من الاختيارين.",
    },
    "track.check.error.no_report": {
        "en": "An answer needs the report number it came from.",
        "ar": "الرد محتاج رقم البلاغ اللي جه منه.",
    },
    "track.check.error.gone": {
        "en": "This defect is no longer on the board, so the answer was not saved.",
        "ar": "العطل ده مش موجود على اللوحة، فالرد ماتحفظش.",
    },
    # --- citizen: spam guard --------------------------------------------
    "spam.blocked": {
        "en": "Too many reports have come from this device in a short time "
        "({limit} in a few minutes). Try again in about {minutes} minutes.",
        "ar": "بلاغات كتيرة جاية من الجهاز ده في وقت قصير "
        "({limit} في كام دقيقة). جرّب تاني بعد حوالي {minutes} دقيقة.",
    },
    "spam.blocked_hint": {
        "en": "This only limits how many reports one device sends at once. A "
        "report you already sent is never lost, and reporting another damaged "
        "spot later works normally.",
        "ar": "الحد ده على عدد البلاغات من جهاز واحد في وقت واحد بس. "
        "أي بلاغ بعته قبل كده مش بيضيع، وتقدر تبلغ عن مكان تاني بعدين عادي.",
    },
    # --- specialists: CSV export ----------------------------------------
    "export.title": {"en": "Export", "ar": "تصدير"},
    "export.caption": {
        "en": "The two tables as CSV, for a spreadsheet, a report or the "
        "maintenance contractor. What you narrow to here is what the file holds.",
        "ar": "الجدولين كملف CSV، للاكسل أو لتقرير أو لمقاول الصيانة. "
        "اللي تضيقه هنا هو اللي هيكون في الملف.",
    },
    "export.filter_type": {
        "en": "Damage type (all when empty)",
        "ar": "نوع الضرر (الكل لو فاضي)",
    },
    "export.filter_status": {
        "en": "Status (all when empty)",
        "ar": "الحالة (الكل لو فاضي)",
    },
    "export.counts": {
        "en": "In the files: {reports} reports, {defects} defects.",
        "ar": "جوه الملفات: {reports} بلاغ، {defects} عيب.",
    },
    "export.narrowed_by": {
        "en": "Damage types: {names}",
        "ar": "أنواع الضرر: {names}",
    },
    "export.narrowed_by_status": {
        "en": "Statuses: {names}",
        "ar": "الحالات: {names}",
    },
    "export.reports_button": {
        "en": "Download the reports",
        "ar": "نزّل البلاغات",
    },
    "export.defects_button": {
        "en": "Download the defects",
        "ar": "نزّل العيوب",
    },
    "export.yes": {"en": "Yes", "ar": "أيوه"},
    "export.no": {"en": "No", "ar": "لأ"},
    "export.col.report": {"en": "Report", "ar": "البلاغ"},
    "export.col.date": {"en": "Date (Cairo)", "ar": "التاريخ (القاهرة)"},
    "export.col.type": {"en": "Damage type", "ar": "نوع الضرر"},
    "export.col.latitude": {"en": "Latitude", "ar": "خط العرض"},
    "export.col.longitude": {"en": "Longitude", "ar": "خط الطول"},
    "export.col.defect_status": {"en": "Repair status", "ar": "حالة الإصلاح"},
    "export.col.duplicate": {"en": "Possible duplicate", "ar": "تكرار محتمل"},
    "export.col.note": {"en": "Note", "ar": "ملاحظة"},
    "export.col.report_id": {"en": "Report ID", "ar": "معرّف البلاغ"},
    "export.col.place": {"en": "Place", "ar": "المكان"},
    "export.col.defect": {"en": "Defect", "ar": "العيب"},
    "export.col.status": {"en": "Status", "ar": "الحالة"},
    "export.col.priority": {"en": "Priority", "ar": "الأولوية"},
    "export.col.reports": {"en": "Reports", "ar": "البلاغات"},
    "export.col.age": {"en": "Age (days)", "ar": "العمر (يوم)"},
    "export.col.first": {"en": "First report", "ar": "أول بلاغ"},
    "export.col.last": {"en": "Last report", "ar": "آخر بلاغ"},
    "export.col.defect_id": {"en": "Defect ID", "ar": "معرّف العيب"},
    "track.no_history": {
        "en": "Nothing has changed yet: a specialist has not looked at this report so far.",
        "ar": "مفيش تغيير لسه: المختصين ما بصوش على البلاغ ده لحد دلوقتي.",
    },
}

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def language_name(code: str) -> str:
    return LANGUAGES.get(code, LANGUAGES[DEFAULT_LANGUAGE])


def is_rtl(lang: str) -> bool:
    return lang in RTL_LANGUAGES


def t(key: str, lang: str = DEFAULT_LANGUAGE, **kwargs: Any) -> str:
    """Look up one string. Falls back to English, then to the key itself."""
    entry = STRINGS.get(key)
    if entry is None:
        return key
    text = entry.get(lang) or entry.get(DEFAULT_LANGUAGE) or ""
    if kwargs:
        text = text.format(**kwargs)
    return text


def missing_keys() -> list[str]:
    """Keys without a non-empty string in every language."""
    return sorted(
        key
        for key, entry in STRINGS.items()
        if any(not str(entry.get(lang, "")).strip() for lang in LANGUAGES)
    )


def placeholder_mismatches() -> dict[str, dict[str, list[str]]]:
    """Keys whose {placeholders} differ between languages.

    Arabic counted nouns (``family.*``) intentionally drop the numeral for one
    and two, so those prefixes are excluded.
    """
    problems: dict[str, dict[str, list[str]]] = {}
    for key, entry in STRINGS.items():
        if key.startswith(NUMERAL_FREE_PREFIXES):
            continue
        sets = {lang: set(_PLACEHOLDER.findall(entry.get(lang, ""))) for lang in LANGUAGES}
        baseline = sets[DEFAULT_LANGUAGE]
        if any(other != baseline for other in sets.values()):
            problems[key] = {lang: sorted(names) for lang, names in sets.items()}
    return problems


def untranslated_keys() -> list[str]:
    """Keys where the Arabic text is identical to the English text."""
    return sorted(
        key
        for key, entry in STRINGS.items()
        if entry.get("ar") and entry.get("ar") == entry.get("en")
        and key not in {"summary.end", "list.separator"}
    )
