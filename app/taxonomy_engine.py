"""Deterministic, evidence-based merchant taxonomy classifier.

The classifier is deliberately conservative.  It prefers an unclassified lead over
an incorrect vertical assignment and never uses the previous category as evidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
import json


def normalize(value: object) -> str:
    text = str(value or "").lower().replace("ي", "ی").replace("ك", "ک").replace("ة", "ه")
    text = text.replace("\u200c", " ").replace("ـ", " ")
    text = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+", " ", text)
    text = re.sub(r"[^\w\sآ-ی]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def phrase_hit(text: str, phrase: str) -> bool:
    phrase = normalize(phrase)
    text = normalize(text)
    if not phrase or not text:
        return False
    return f" {phrase} " in f" {text} "


# Only merchant-specific phrases belong here. Generic words such as فروشگاه، خرید،
# محصول، آنلاین and خدمات are intentionally absent.
RULES: dict[str, tuple[str, ...]] = {
    "تجهیزات الکترونیکی اداری": ("پرینتر", "چاپگر", "اسکنر", "دستگاه کپی", "کارتریج", "تونر", "ویدئو پروژکتور", "بارکدخوان", "صندوق فروشگاهی", "ماشین اداری"),
    "رایانه، قطعات و نمایشگر": ("کامپیوتر", "رایانه", "کیس کامپیوتر", "مانیتور", "مادربرد", "کارت گرافیک", "پردازنده", "هارد دیسک", "حافظه اس اس دی", "ssd", "ram", "سرور شبکه", "قطعات کامپیوتر"),
    "کالای دیجیتال کارکرده": ("موبایل کارکرده", "گوشی کارکرده", "لپ تاپ استوک", "لپتاپ استوک", "کامپیوتر استوک", "کالای دیجیتال دست دوم", "کالای دیجیتال کارکرده"),
    "گوشی موبایل": ("گوشی موبایل", "موبایل", "فروش موبایل", "موبایل فروشی", "آیفون", "iphone", "گوشی سامسونگ", "گوشی شیائومی"),
    "گیمینگ و دستگاه‌های هوشمند": ("پلی استیشن", "playstation", "ایکس باکس", "xbox", "کنسول بازی", "لوازم گیمینگ", "گیمینگ", "ساعت هوشمند", "خانه هوشمند", "تجهیزات هوشمند", "گجت هوشمند", "کیف پول سخت افزاری"),
    "لپ‌تاپ و تبلت": ("لپ تاپ", "لپتاپ", "تبلت", "مک بوک", "macbook", "آیپد", "ipad"),
    "لوازم جانبی": ("لوازم جانبی موبایل", "لوازم جانبی کامپیوتر", "قاب موبایل", "گلس موبایل", "شارژر موبایل", "کابل شارژ", "پاوربانک", "هندزفری", "هدفون", "کیبورد", "ماوس"),

    "اکسسوری": ("اکسسوری زنانه", "اکسسوری مردانه", "اکسسوری", "کیف زنانه", "کیف مردانه", "کیف چرمی", "کیف", "کمربند", "شال و روسری", "شال", "روسری", "عینک آفتابی", "کلاه", "جوراب", "کراوات"),
    "پوشاک": ("فروشگاه پوشاک", "پوشاک", "لباس", "لباس زنانه", "لباس مردانه", "لباس بچگانه", "مانتو", "شلوار", "پیراهن", "تیشرت", "لباس زیر", "پوشاک زنانه", "پوشاک مردانه", "پوشاک بچگانه", "پوشاک پزشکی", "لباس پزشکی"),
    "پوشاک ورزشی و فضای باز": ("لباس ورزشی", "پوشاک ورزشی", "لباس کوهنوردی", "پوشاک کوهنوردی", "لباس اسکی", "مایو ورزشی"),
    "کفش": ("فروشگاه کفش", "کفش", "کفش زنانه", "کفش مردانه", "کفش بچگانه", "کتانی", "کتونی", "صندل", "کفش ورزشی", "کفش چرم"),

    "تنقلات و شیرینی": ("شیرینی", "شکلات", "آجیل", "خشکبار", "تنقلات", "بیسکویت", "کیک", "پاستیل", "چیپس", "پاپ کورن"),
    "خواربار و مواد اولیه غذایی": ("برنج", "حبوبات", "ادویه", "روغن خوراکی", "آرد", "قند و شکر", "مواد غذایی", "سوپرمارکت", "هایپرمارکت", "زعفران"),
    "غذای آماده و منجمد": ("غذای آماده", "غذای منجمد", "فست فود منجمد", "پیتزا نیمه آماده", "کنسرو", "ناگت", "سوسیس", "کالباس"),
    "گوشت، مرغ و آبزیان": ("گوشت", "مرغ", "ماهی", "میگو", "آبزیان", "پروتئینی", "قصابی"),
    "لبنیات و صبحانه": ("لبنیات", "شیر و پنیر", "پنیر", "کره", "ماست", "عسل", "مربا", "صبحانه"),
    "میوه و سبزیجات": ("میوه", "سبزیجات", "صیفی جات", "میوه خشک", "سبزی تازه"),
    "نوشیدنی‌ها": ("قهوه", "چای", "دمنوش", "آبمیوه", "نوشیدنی", "قهوه ساز تخصصی"),
    "مادر و کودک": ("سیسمونی", "مادر و کودک", "نوزاد", "پوشک بچه", "شیشه شیر", "غذای کودک", "کالسکه"),
    "مراقبت حیوانات خانگی": ("غذای سگ", "غذای گربه", "پت شاپ", "پت شاپ", "حیوانات خانگی", "لوازم حیوانات"),
    "شوینده و مراقبت خانه": ("مواد شوینده", "شوینده", "مایع ظرفشویی", "مایع لباسشویی", "محصولات نظافت", "دستمال کاغذی", "پاک کننده سطوح"),

    "سکه": ("سکه طلا", "سکه امامی", "سکه بهار آزادی", "نیم سکه", "ربع سکه", "سکه پارسیان"),
    "طلا و جواهر": ("طلا و جواهر", "فروش طلا", "طلای آب شده", "طلای دست دوم", "جواهری", "زیورآلات طلا", "نقره فروشی", "فروش نقره", "انگشتر طلا", "گردنبند طلا"),

    "آرایش و محصولات زیبایی": ("لوازم آرایشی", "محصولات آرایشی", "آرایش صورت", "رژ لب", "ریمل", "کرم پودر", "لاک ناخن", "لوازم کاشت ناخن"),
    "بهداشت و مراقبت شخصی": ("بهداشت شخصی", "محصولات بهداشتی شخصی", "بهداشت دهان", "مسواک", "خمیر دندان", "نوار بهداشتی", "ضد تعریق", "اصلاح صورت"),
    "عطر و رایحه": ("عطر", "ادکلن", "پرفیوم", "اسانس عطر", "رایحه"),
    "مراقبت پوست": ("مراقبت پوست", "محصولات پوستی", "ضد آفتاب", "آبرسان پوست", "سرم پوستی", "کرم پوست", "پاک کننده صورت"),
    "مراقبت مو": ("مراقبت مو", "محصولات مو", "شامپو", "ماسک مو", "رنگ مو", "تقویت مو"),
    "تجهیزات و ملزومات پزشکی": ("تجهیزات پزشکی", "لوازم پزشکی", "کالای پزشکی", "فشارسنج", "تب سنج", "ویلچر", "ارتوپدی", "لوازم مصرفی پزشکی"),
    "تغذیه و مکمل": ("مکمل ورزشی", "مکمل غذایی", "پروتئین وی", "کراتین", "ویتامین", "مکمل بدنسازی"),
    "داروخانه و دارو": ("داروخانه", "داروی", "دارو ", "داروخانه آنلاین"),

    "تجهیزات صنعتی و حرفه‌ای": ("تجهیزات صنعتی", "ماشین آلات صنعتی", "ابزار صنعتی", "اتوماسیون صنعتی", "تجهیزات جوشکاری", "کمپرسور صنعتی", "پمپ صنعتی", "تجهیزات آشپزخانه صنعتی", "تجهیزات رستوران", "تجهیزات کافه", "تجهیزات کافی شاپ", "تجهیزات فست فود"),
    "ابزار و یراق‌آلات": ("ابزار و یراق", "فروشگاه ابزار", "ابزار فروشی", "ابزارآلات", "ابزار آلات", "دریل", "فرز", "پیچ و مهره", "یراق آلات", "ابزار برقی", "ابزار دستی"),
    "باغ و فضای باز": ("لوازم باغبانی", "تجهیزات باغبانی", "گل و گیاه", "نهال", "بذر", "گلدان", "فضای سبز", "مبلمان فضای باز"),
    "خانه و آشپزخانه": ("لوازم آشپزخانه", "ظروف آشپزخانه", "ظروف پذیرایی", "ظروف کافه", "ظروف رستوران", "ملزومات کافه", "لوازم کافی شاپ", "مبلمان", "دکوراسیون", "کالای خواب", "فرش", "پرده", "لوستر", "چینی بهداشتی", "سرویس بهداشتی", "روشویی", "سنگ توالت", "توالت فرنگی", "شیرآلات", "کابین دوش", "سینک ظرفشویی", "پلاسکو"),
    "لوازم خانگی و الکترونیکی": ("لوازم خانگی", "یخچال", "ماشین لباسشویی", "ماشین ظرفشویی", "تلویزیون", "جاروبرقی", "مایکروویو", "کولر گازی", "اجاق گاز"),
    "محصولات خودرو و موتورسیکلت": ("لوازم یدکی", "قطعات خودرو", "قطعات موتورسیکلت", "لوازم خودرو", "لاستیک خودرو", "تایر", "روغن موتور", "باتری خودرو", "آپشن خودرو"),
    "کتاب، اسباب‌بازی و سرگرمی": ("کتاب", "کتابفروشی", "اسباب بازی", "بازی فکری", "لوازم التحریر", "ساز موسیقی", "لوازم موسیقی", "محصولات فرهنگی"),
    "تجهیزات ورزش و فضای باز": ("لوازم ورزشی", "تجهیزات ورزشی", "لوازم کوهنوردی", "تجهیزات کوهنوردی", "دوچرخه", "تجهیزات کمپینگ", "لوازم ماهیگیری", "تجهیزات غواصی"),

    "آموزش و مهارت‌آموزی": ("آموزشگاه", "دوره آموزشی", "کلاس آنلاین", "آموزش زبان", "آموزش موسیقی", "مهارت آموزی", "دانشگاه", "مدرسه آنلاین"),
    "خدمات خانه و ملک": ("نظافت منزل", "تعمیرات منزل", "تاسیسات ساختمان", "املاک", "خرید و فروش ملک", "بازسازی ساختمان", "دکوراسیون داخلی"),
    "اشتراک و محتوای دیجیتال": ("اشتراک فیلم", "اشتراک موسیقی", "اکانت پرمیوم", "گیفت کارت", "کتاب الکترونیکی", "محتوای دیجیتال", "اشتراک نرم افزار"),
    "خدمات فناوری": ("طراحی سایت", "برنامه نویسی", "نرم افزار سازمانی", "هاستینگ", "هاست", "ثبت دامنه", "خدمات شبکه", "امنیت سایبری", "سئو سایت"),
    "مخابرات و ارتباطات": ("اینترنت", "سیم کارت", "اپراتور تلفن", "خدمات مخابرات", "تلفن اینترنتی"),
    "خدمات اجاره": ("اجاره خودرو", "اجاره تجهیزات", "کرایه تجهیزات", "اجاره لباس", "اجاره اقامتگاه"),
    "خدمات حقوقی و اداری": ("وکیل", "خدمات حقوقی", "ثبت شرکت", "دفتر ترجمه", "خدمات اداری", "مشاوره حقوقی"),
    "خدمات شخصی و خانواده": ("خدمات پرستاری", "پرستار کودک", "مهد کودک", "خشکشویی", "قالیشویی", "خدمات مهاجرت"),
    "خدمات مذهبی، خیریه و اجتماعی": ("خیریه", "نذورات", "کمک مردمی", "خدمات مذهبی"),
    "خدمات رسانه و خلاقیت": ("آتلیه", "عکاسی", "فیلمبرداری", "تولید محتوا", "طراحی گرافیک", "تبلیغات", "چاپ و بسته بندی"),
    "خدمات کسب‌وکار و حرفه‌ای": ("مشاوره کسب و کار", "حسابداری", "منابع انسانی", "بازاریابی", "خدمات شرکتی", "تحقیقات بازار"),
    "خدمات پرداخت و دیجیتال بین‌المللی": ("پی پال", "paypal", "پرداخت ارزی", "حساب بین المللی", "خرید بین المللی", "ویزا کارت", "مستر کارت", "ارز دیجیتال"),
    "خدمات مالی و بیمه": ("بیمه", "کارگزاری بورس", "سرمایه گذاری", "وام", "خدمات مالی", "صرافی"),
    "حمل‌ونقل و ارسال": ("پست و ارسال", "حمل و نقل", "باربری", "پیک موتوری", "ارسال مرسوله", "اسباب کشی"),
    "خدمات خودرو": ("تعمیرگاه خودرو", "کارواش", "صافکاری", "مکانیکی", "سرویس خودرو", "دیتیلینگ خودرو"),
    "خدمات زیبایی": ("سالن زیبایی", "آرایشگاه", "خدمات کاشت ناخن", "سالن کاشت ناخن", "خدمات پوست", "خدمات مو", "لیزر مو", "کلینیک زیبایی"),
    "خدمات سلامت و پزشکی": ("کلینیک پزشکی", "پزشک", "دندانپزشکی", "آزمایشگاه", "فیزیوتراپی", "روانشناس", "نوبت دهی پزشکی", "خدمات درمانی"),
    "خدمات ورزش و تندرستی": ("باشگاه ورزشی", "مربی ورزشی", "یوگا", "استخر", "ماساژ", "خدمات تناسب اندام"),
    # «کافه» به‌تنهایی نام رایج فروشگاه‌های قهوه، کالای دیجیتال و حتی
    # آموزشگاه‌هاست. فقط عبارت‌هایی که واقعاً ارائه خدمت حضوری/پذیرایی را
    # نشان می‌دهند برای Services استفاده می‌شوند؛ کالای خوراکی به FMCG می‌رود.
    "خدمات غذا و پذیرایی": ("رستوران", "کافه رستوران", "کافی شاپ", "کترینگ", "سفارش غذا", "تهیه غذا", "تالار پذیرایی", "رزرو میز", "منوی رستوران"),
    "خدمات حیوانات خانگی": ("دامپزشکی", "آرایش حیوانات", "پانسیون حیوانات", "خدمات پت"),
    "بلیت، عضویت و دسترسی": ("فروش بلیت", "خرید بلیت", "عضویت باشگاه", "بلیط سینما", "بلیط کنسرت"),
    "رویداد و سرگرمی": ("برگزاری رویداد", "کنسرت", "تئاتر", "اتاق فرار", "شهربازی", "تفریح گروهی"),
    "سفر و گردشگری": ("آژانس مسافرتی", "تور مسافرتی", "رزرو هتل", "رزرو اقامتگاه", "بلیط هواپیما", "گردشگری"),
    "ورزش و تفریح": ("رزرو زمین ورزشی", "مجموعه ورزشی", "تفریحات آبی", "باشگاه تفریحی"),
}

NORMALIZED_RULES = {category: tuple((phrase, normalize(phrase)) for phrase in phrases)
                    for category, phrases in RULES.items()}

def load_reference_aliases() -> dict[str, str]:
    path = Path(__file__).with_name("taxonomy_reference.json")
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("aliases", {})


REFERENCE_ALIASES = load_reference_aliases()
REFERENCE_MAX_WORDS = max((len(x.split()) for x in REFERENCE_ALIASES), default=1)

# Exact legacy SSU labels whose meaning maps cleanly to the approved taxonomy.
# Broad labels (for example «دیجیتال»، «خدمات» or «مواد غذایی تازه») stay out of
# this table because forcing them into a leaf category would create bad CRM data.
LEGACY_SSU_CATEGORY_MAP = {
    "لوازم دکوراتیو خانه": "خانه و آشپزخانه",
    "لوازم برقی خانه": "لوازم خانگی و الکترونیکی",
    "تجهیزات و لوازم جانبی دیجیتال": "لوازم جانبی",
    "تجهیزات ولوازم جانبی دیجیتال": "لوازم جانبی",
    "لوازم غیر برقی خانه": "خانه و آشپزخانه",
    "لوازم یدکی و مصرفی خودرو": "محصولات خودرو و موتورسیکلت",
    "ابزار و یدک خودرو": "محصولات خودرو و موتورسیکلت",
    "ساعت و عینک": "اکسسوری",
    "اکسسوری و بدلیجات": "اکسسوری",
    "جانبی دیجیتال": "لوازم جانبی",
    "گجت و جانبی دیجیتال": "گیمینگ و دستگاه‌های هوشمند",
    "کودک و نوزاد": "مادر و کودک",
    "تجهیزات کمپ و ورزشی": "تجهیزات ورزش و فضای باز",
    "تجهیزات ورزشی و کوهنوردی": "تجهیزات ورزش و فضای باز",
    "پوشاک ورزشی": "پوشاک ورزشی و فضای باز",
    "سوپرمارکت": "خواربار و مواد اولیه غذایی",
    "نقره": "طلا و جواهر",
    "نقره اکسسوری و بدلیجات": "طلا و جواهر",
    "آلات موسیقی": "کتاب، اسباب‌بازی و سرگرمی",
    "کتاب و لوازم التحریر و اسباب بازی": "کتاب، اسباب‌بازی و سرگرمی",
    "کتاب و لوازم التحریر": "کتاب، اسباب‌بازی و سرگرمی",
    "لوازم التحریر": "کتاب، اسباب‌بازی و سرگرمی",
    "خدمات و تعمیرات خودرو": "خدمات خودرو",
    "پت شاپ": "مراقبت حیوانات خانگی",
    "اقامتگاه و آژانس مسافرتی": "سفر و گردشگری",
    "خدمات گردشگری اقامتگاه آژانس مسافرتی و تور": "سفر و گردشگری",
    "تور داخلی": "سفر و گردشگری",
    "سفر": "سفر و گردشگری",
    "آرایشگاه": "خدمات زیبایی",
    "کلینیک زیبایی": "خدمات زیبایی",
    "باشگاه ورزشی": "خدمات ورزش و تندرستی",
    "کلینیک دندان پزشکی": "خدمات سلامت و پزشکی",
}


@dataclass(frozen=True)
class Classification:
    owning_vertical: str | None
    super_category_fa: str | None
    category_fa: str | None
    confidence: int
    review_status: str
    evidence: tuple[str, ...]
    runner_up: str | None = None


def load_rows(path: str | Path = "/app/taxonomy.json") -> dict[str, dict]:
    p = Path(path)
    if not p.exists():
        p = Path(__file__).resolve().parents[2] / "taxonomy.json"
    return {x["category_fa"]: x for x in json.loads(p.read_text(encoding="utf-8"))["categories"]}


def classify_fields(fields: dict[str, object], taxonomy_path: str | Path = "/app/taxonomy.json") -> Classification:
    taxonomy = load_rows(taxonomy_path)
    weights = {"business_name": 7.0, "seo_title": 6.0, "seo_h1": 6.0,
               "seo_meta_description": 3.0, "source_hint": 5.0,
               # This field was generated by the legacy classifier for many
               # records, so it may only corroborate independent evidence.
               "product_categories": 0.5, "body": 0.35}
    scores: dict[str, float] = {cat: 0.0 for cat in taxonomy}
    primary_scores: dict[str, float] = {cat: 0.0 for cat in taxonomy}
    evidence: dict[str, list[str]] = {cat: [] for cat in taxonomy}
    raw_source_category = str(fields.get("source_hint") or "").split("|", 1)[0].strip()
    mapped_source_category = LEGACY_SSU_CATEGORY_MAP.get(normalize(raw_source_category))
    if mapped_source_category in taxonomy:
        scores[mapped_source_category] += 8.0
        primary_scores[mapped_source_category] += 8.0
        evidence[mapped_source_category].append(
            f"source_category_exact:{raw_source_category}"
        )
    for field, weight in weights.items():
        text = normalize(fields.get(field))
        if not text:
            continue
        padded = f" {text} "
        for category, phrases in NORMALIZED_RULES.items():
            if category not in taxonomy:
                continue
            hits = [original for original, phrase in phrases if f" {phrase} " in padded]
            if not hits:
                continue
            # Multiple independent phrases strengthen a result, but long page bodies
            # cannot overwhelm precise title/name evidence.
            # A specific multi-word phrase must beat a generic contained word
            # (e.g. «کیف پول سخت افزاری» over the generic «کیف»).
            specificity = min(3, max(len(normalize(hit).split()) for hit in hits) - 1)
            contribution = weight * (1 + min(2, len(hits) - 1) * .35 + specificity * .15)
            scores[category] += contribution
            primary_scores[category] += contribution
            evidence[category].extend(f"{field}:{p}" for p in hits[:3])
        # Deep taxonomy labels are supporting evidence only. Exact, unique
        # labels are considered in precise merchant fields and never in the
        # full page body, where menus and unrelated text cause false matches.
        if field in {"business_name", "seo_title", "seo_h1", "source_hint"} and REFERENCE_ALIASES:
            tokens = text.split()
            matched = set()
            for size in range(1, min(REFERENCE_MAX_WORDS, len(tokens)) + 1):
                for start in range(0, len(tokens) - size + 1):
                    phrase = " ".join(tokens[start:start + size])
                    category = REFERENCE_ALIASES.get(phrase)
                    if category and category in taxonomy:
                        matched.add((category, phrase))
            for category, phrase in matched:
                contribution = min(weight, 5.0) * (1.0 + min(3, len(phrase.split()) - 1) * .15)
                scores[category] += contribution
                evidence[category].append(f"reference:{field}:{phrase}")
    # Curated primary rules always outrank the imported reference. The deep
    # tree may fill a gap, but cannot overturn an explicit merchant rule.
    effective_scores = primary_scores if any(primary_scores.values()) else scores
    ranked = sorted(effective_scores.items(), key=lambda x: x[1], reverse=True)
    top_cat, top = ranked[0] if ranked else (None, 0)
    runner_cat, runner = ranked[1] if len(ranked) > 1 else (None, 0)
    # «ارسال» برای یک کسب‌وکار غذایی یعنی محصول فیزیکی؛ چنین مرچنتی نباید
    # صرفاً به‌خاطر واژه‌های کافه/رستوران در Services قرار بگیرد. اگر نوع
    # محصول غذایی قابل تشخیص است، همان کتگوری FMCG انتخاب می‌شود؛ در غیر این
    # صورت نتیجه برای بررسی انسانی باز می‌ماند.
    precise_text = normalize(" ".join(str(fields.get(k) or "") for k in (
        "business_name", "seo_title", "seo_h1", "seo_meta_description", "source_hint"
    )))
    shipping_phrases = (
        "ارسال", "تحویل درب منزل", "پست پیشتاز", "ارسال به سراسر کشور",
        "ارسال فوری", "ارسال رایگان", "shipping", "delivery",
    )
    physical_delivery = any(phrase_hit(precise_text, p) for p in shipping_phrases)
    commerce_markers = ("فروشگاه", "خرید", "فروش", "عرضه", "پخش", "قیمت", "محصول")
    physical_commerce = physical_delivery or any(phrase_hit(precise_text, p) for p in commerce_markers)
    top_vertical = (taxonomy.get(top_cat) or {}).get("owning_vertical")
    if top_vertical == "Services" and physical_commerce:
        physical_ranked = sorted(
            ((cat, effective_scores.get(cat, 0.0)) for cat, item in taxonomy.items()
             if item.get("owning_vertical") != "Services"),
            key=lambda x: x[1], reverse=True,
        )
        physical_cat, physical_score = physical_ranked[0]
        if physical_score > 0:
            old_service, old_score = top_cat, top
            top_cat, top = physical_cat, max(physical_score, old_score + 2.5)
            runner_cat, runner = old_service, old_score
            signal = "ارسال کالای فیزیکی" if physical_delivery else "فروش کالای فیزیکی"
            evidence[top_cat].append(f"physical_commerce:{signal}")
        elif physical_delivery:
            return Classification(None, None, None, 60,
                                  "نیازمند بررسی: کالای فیزیکی با ارسال، کتگوری نامشخص",
                                  ("physical_delivery:ارسال کالای فیزیکی",), top_cat)
    if not top_cat or top < 4.5:
        return Classification(None, None, None, 0, "نیازمند بررسی: شواهد ناکافی", tuple())
    margin = top - runner
    # Strong title/name evidence can be accepted with a smaller margin. Otherwise
    # ambiguous multi-category stores go to review instead of a forced assignment.
    strong = any(x.startswith(("business_name:", "seo_title:", "seo_h1:")) for x in evidence[top_cat])
    confidence = int(min(96, 42 + top * 4 + max(0, margin) * 2))
    if margin < 2.0 or (top < 6 and not strong):
        return Classification(None, None, None, min(confidence, 64),
                              "نیازمند بررسی: چند دسته محتمل", tuple(evidence[top_cat]), runner_cat)
    item = taxonomy[top_cat]
    status = "تأیید خودکار نسخه ۲" if confidence >= 78 else "نیازمند بررسی: اطمینان متوسط"
    return Classification(item["owning_vertical"], item["super_category_fa"], top_cat,
                          confidence, status, tuple(evidence[top_cat]), runner_cat)

