"""Ready-made reports (English / Arabic) that work WITHOUT the AI (no API key, no internet)."""
from . import tools


def _t(lang, en, ar):
    return ar if lang == "ar" else en


TIERS = {"en": {"P1": "P1 – Critical (point on building)", "P2": "P2 – High (borrowed point)",
                "P3": "P3 – Watch", "P4": "P4 – Normal"},
         "ar": {"P1": "P1 – حرج (النقطة على المبنى)", "P2": "P2 – عالي (نقطة مستعارة)",
                "P3": "P3 – مراقبة", "P4": "P4 – طبيعي"}}

DRIVERS = {"en": {"speed rule only (severe_physical), not the model": "Speed rule only (severe_physical), **not** the model",
                  "model score": "Model score", "model AND speed rule": "Model + speed rule",
                  "subsiding or CUSUM alert, but not high risk": "Subsiding or CUSUM alert, but not high risk",
                  "no rule triggered": "No rule triggered"},
           "ar": {"speed rule only (severe_physical), not the model": "قاعدة السرعة بس (severe_physical)، **مش** الموديل",
                  "model score": "درجة الموديل", "model AND speed rule": "الموديل + قاعدة السرعة",
                  "subsiding or CUSUM alert, but not high risk": "هبوط أو تنبيه CUSUM، بس مش خطر عالي",
                  "no rule triggered": "مفيش قاعدة اتفعّلت"}}


def _tier(t, lang):
    return TIERS[lang].get(str(t)[:2], t)


def building_report(building_id: str, lang: str = "en") -> tuple[str, list]:
    d = tools.get_building(building_id)
    if "error" in d:
        return f"⚠️ {d['error']}", []
    b, why, px = d["building"], d["why_this_tier"], d["radar_pixel"]
    T = lambda en, ar: _t(lang, en, ar)
    mm, mmyr, m = T("mm", "مم"), T("mm/yr", "مم/سنة"), T("m", "م")
    driver = DRIVERS[lang].get(why["decided_by"], why["decided_by"])
    cusum = f"{b['cusum_alert']}{' (' + str(b['changepoint_date']) + ')' if b['cusum_alert'] else ''}"
    md = [f"## {T('Building', 'المبنى')} {b['building_id']} ({b['cluster_id']})",
          f"**{T('Tier', 'التصنيف')}:** {_tier(b['priority_tier'], lang)}  \n**{T('Main driver', 'السبب الأساسي')}:** {driver}",
          f"| {T('Indicator', 'المؤشر')} | {T('Value', 'القيمة')} |", "|---|---|",
          f"| {T('Long-term velocity (LOS)', 'السرعة طويلة المدى (LOS)')} | {b['trend_vel_mm_yr']} {mmyr} |",
          f"| {T('Velocity, last 120 days', 'السرعة آخر 120 يوم')} | {b['vel_last_120d_mm_yr']} {mmyr} |",
          f"| {T('Net displacement (whole record)', 'الإزاحة الكلية (المدة كلها)')} | {b['net_disp_mm']} {mm} |",
          f"| {T('Difference from neighbours (Z)', 'الفرق عن الجيران (Z)')} | {b['neighborhood_z_score']} |",
          f"| {T('Model score (final_risk_score)', 'درجة الموديل (final_risk_score)')} | {b['final_risk_score']} |",
          f"| {T('CUSUM alert', 'تنبيه CUSUM')} | {cusum} |",
          f"| {T('Join type / distance', 'نوع الربط / المسافة')} | {b['join_type']} / {b['min_dist_m']} {m} |",
          f"| {T('Rank in cluster by model score', 'ترتيبه في المنطقة حسب درجة الموديل')} | {d['rank_in_cluster_by_final_risk_score']} |",
          "", f"**{T('Rule details', 'تفاصيل القواعد')}:**"] + [f"- `{c}`" for c in why["checks"]]
    n = px["buildings_sharing_this_pixel"]
    md += ["", T(f"**Radar point:** `{px['unique_ps_id']}` — shared by **{n} buildings** with identical values "
                 "(pixel ≈80 m), so these numbers describe the ground at this spot, not the building itself.",
                 f"**نقطة الرادار:** `{px['unique_ps_id']}`، ومعاه **{n} مبنى** بنفس القيم بالظبط (البكسل ≈80 م)، "
                 "فالأرقام دي بتوصف الأرض في المكان، مش المبنى نفسه.")]
    era = d.get("velocity_before_and_after_gap")
    if era:
        md += ["", T(f"⚠️ **No satellite images Dec 2021 – May 2025.** Velocity before the gap: **{era['before_gap_mm_yr']}**, after it: "
                     f"**{era['after_gap_mm_yr']}** {mmyr}. Movement during the gap is unknown, so the long-term velocity above is probably too slow.",
                     f"⚠️ **مفيش صور قمر صناعي من ديسمبر 2021 لمايو 2025.** السرعة قبل الفجوة: **{era['before_gap_mm_yr']}**، وبعدها: "
                     f"**{era['after_gap_mm_yr']}** {mmyr}. الحركة وقت الفجوة مش معروفة، فالسرعة طويلة المدى اللي فوق غالباً أقل من الحقيقي.")]
    if "forecast" in d:
        f = d["forecast"]
        md += ["", f"**{T('12-month forecast', 'التنبؤ لـ 12 شهر')}:**"]
        if f.get("forecast_6m_delta_mm") is not None:
            md.append(f"- {T('Expected change over 6 months', 'التغيّر المتوقع خلال 6 شهور')}: {f['forecast_6m_delta_mm']} {mm} "
                      f"{T('(more reliable)', '(أدق)')}")
        md += [f"- {T('Expected change over 12 months', 'التغيّر المتوقع خلال 12 شهر')}: {f['forecast_12m_delta_mm']} {mm}"]
        if f.get("selected_model"):
            md.append(f"- {T('Model chosen for this radar point', 'الموديل اللي اتختار للنقطة دي')}: `{f['selected_model']}` "
                      f"({T('backtest RMSE', 'غلط الاختبار RMSE')} {f.get('backtest_rmse_mm')} {mm})")
        md += [f"- {T('Breached 95% band at the end of the test', 'كسر حدود الثقة 95% في آخر الاختبار')}: {f['recent_breach_95ci']}",
               f"- {T('Status', 'الحالة')}: {f['forecast_status']}"]
    notes = []
    if why["decided_by"].startswith("speed rule"):
        notes.append(T("The high tier comes from a **velocity threshold** chosen by the team, not from the model.",
                       "التصنيف العالي جاي من **حد سرعة** اختاره الفريق، مش من الموديل."))
    if b["join_type"] == "nearest_fallback":
        notes.append(T(f"The radar point is **borrowed** from {b['min_dist_m']} m away.",
                       f"النقطة **مستعارة** من مكان على بُعد {b['min_dist_m']} م."))
    if b["neighborhood_z_score"] is not None and abs(b["neighborhood_z_score"]) < 1:
        notes.append(T("The building moves **like its neighbours** (Z ≈ 0): uniform, not differential, subsidence.",
                       "المبنى بيتحرك **زي جيرانه** (Z قريب من صفر)، يعني هبوط منتظم مش متفاوت."))
    if notes:
        md += ["", f"**{T('Notes', 'ملاحظات')}:**"] + [f"- {x}" for x in notes]
    img = tools.plot_timeseries([b["building_id"]]).get("image")
    return "\n".join(md), [img] if img else []


def cluster_report(cluster_id: str, lang: str = "en") -> tuple[str, list]:
    T = lambda en, ar: _t(lang, en, ar)
    comp = {c["cluster_id"]: c for c in tools.compare_clusters()["clusters"]}
    cid = tools.query_cluster(cluster_id)
    if cid not in comp:
        return f"⚠️ {cluster_id} {T('not found', 'مش موجود')}", []
    c = comp[cid]
    ov = {p["cluster_id"]: p for p in tools.project_overview()["per_cluster"]}[cid]
    top = tools.query_buildings(cluster_id=cid, top_n=5)["rows"]
    fast, seen = [], set()
    for r in tools.query_buildings(cluster_id=cid, sort_by="trend_vel_mm_yr", ascending=True, top_n=50)["rows"]:
        if r["unique_ps_id"] not in seen:
            seen.add(r["unique_ps_id"]); fast.append(r)
    fast = fast[:5]
    mmyr, mm = T("mm/yr", "مم/سنة"), T("mm", "مم")
    md = [f"## {cid}",
          f"- **{T('Buildings', 'المباني')}:** {c['buildings']} | **{T('Radar points', 'نقط الرادار')}:** {c['radar_pixels']} "
          f"(≈{ov['buildings_per_pixel_avg']} {T('buildings per point', 'مبنى لكل نقطة')})",
          f"- **{T('Median velocity', 'وسيط السرعة')}:** {c['median_trend_vel_mm_yr']} {mmyr} | "
          f"**{T('Fastest point', 'أسرع نقطة')}:** {c['fastest_trend_vel_mm_yr']} {mmyr}",
          f"- **{T('Median net displacement', 'وسيط الإزاحة الكلية')}:** {c['median_net_disp_mm']} {mm} | "
          f"**{T('MintPy reference date', 'تاريخ المرجع في MintPy')}:** {c['mintpy_reference_date']}",
          f"- **{T('Share P1+P2', 'نسبة P1+P2')}:** {c['share_P1_P2']:.0%} | "
          f"**{T('Points with CUSUM alert', 'نقط فيها تنبيه CUSUM')}:** {c['cusum_alert_pixels']}",
          "", f"| {T('Tier', 'التصنيف')} | {T('Count', 'العدد')} |", "|---|---|"]
    md += [f"| {_tier(k, lang)} | {v} |" for k, v in ov["tiers"].items()]
    h = [T("Building", "المبنى"), T("Point", "النقطة"), T("Tier", "التصنيف"), T("Velocity", "السرعة"), T("Score", "الدرجة")]
    md += ["", f"**{T('Top 5 by model score', 'أعلى 5 في درجة الموديل')}:**", "| " + " | ".join(h) + " |", "|---|---|---|---|---|"]
    md += [f"| {r['building_id']} | {r['unique_ps_id']} | {r['priority_tier'][:2]} | {r['trend_vel_mm_yr']} | {r['final_risk_score']} |" for r in top]
    md += ["", f"**{T('5 fastest-subsiding radar points (one example building each)', 'أسرع 5 نقط رادار في الهبوط (مثال لمبنى على كل نقطة)')}:**",
           "| " + " | ".join(h[:4]) + " |", "|---|---|---|---|"]
    md += [f"| {r['building_id']} | {r['unique_ps_id']} | {r['priority_tier'][:2]} | {r['trend_vel_mm_yr']} |" for r in fast]
    ev = c.get("median_velocity_mm_yr_before_after_gap")
    if ev:
        md += ["", T(f"⚠️ **Data gap (Dec 2021 – May 2025):** median velocity before **{ev['before_gap']}**, after **{ev['after_gap']}** {mmyr}. "
                     "The whole-record velocity and the tiers are probably diluted by the unmeasured years.",
                     f"⚠️ **فجوة في البيانات (ديسمبر 2021 – مايو 2025):** وسيط السرعة قبلها **{ev['before_gap']}**، وبعدها **{ev['after_gap']}** {mmyr}. "
                     "السرعة على المدة كلها والتصنيفات غالباً متأثرة بالسنين اللي ماتقاستش.")]
    if abs(c["median_neighborhood_z"] or 0) < 0.5 and c["share_P1_P2"] > 0.5:
        md += ["", T("⚠️ Most of this cluster is P1/P2 and buildings move together (Z ≈ 0): the tier here comes mostly "
                     "from the **velocity rule**, and the subsidence is **uniform**, not differential.",
                     "⚠️ أغلب المنطقة P1/P2 والمباني بتتحرك زي بعض (Z ≈ 0): التصنيف هنا جاي غالباً من **قاعدة السرعة**، "
                     "والهبوط **منتظم** مش متفاوت.")]
    fs = tools.forecast_summary(cid)
    fc = fs.get("clusters", {}).get(cid)
    if fc:
        md += ["", f"**{T('12-month forecast', 'التنبؤ لـ 12 شهر')}:**",
               f"- {T('Median change in 12 months (radar points)', 'وسيط التغيّر خلال 12 شهر (نقط الرادار)')}: "
               f"{fc['forecast_12m_delta_mm_points']['median']} {mm} "
               f"({T('range', 'من')} {fc['forecast_12m_delta_mm_points']['min']} {T('to', 'لـ')} "
               f"{fc['forecast_12m_delta_mm_points']['max']})"]
        if fc.get("forecast_6m_delta_mm_median") is not None:
            md.append(f"- {T('Median change in 6 months', 'وسيط التغيّر خلال 6 شهور')}: {fc['forecast_6m_delta_mm_median']} {mm}")
        if fc.get("backtest_rmse_mm_median") is not None:
            md.append(f"- {T('Median backtest error (RMSE)', 'وسيط غلط الاختبار (RMSE)')}: {fc['backtest_rmse_mm_median']} {mm}")
        if fc.get("winning_models_points"):
            md.append(f"- {T('Winning models (points)', 'الموديلات اللي كسبت (نقط)')}: "
                      + ", ".join(f"{k}: {v}" for k, v in fc["winning_models_points"].items()))
        if fc.get("forecast_status_buildings"):
            md += ["", f"| {T('Forecast status', 'حالة التنبؤ')} | {T('Buildings', 'المباني')} |", "|---|---|"]
            md += [f"| {k} | {v} |" for k, v in fc["forecast_status_buildings"].items()]
    img = tools.plot_cluster_map(cid).get("image")
    return "\n".join(md), [img] if img else []


def checks_report(cluster_id: str = "", lang: str = "en") -> str:
    T = lambda en, ar: _t(lang, en, ar)
    q = tools.quality_checks(cluster_id)
    scope = q["scope"] if lang == "en" else {"all clusters": "كل المناطق"}.get(q["scope"], q["scope"])
    md = [f"## {T('Quality checks', 'فحوصات الجودة')} ({scope})",
          f"| {T('Status', 'الحالة')} | {T('Check', 'الفحص')} | {T('Details', 'التفاصيل')} | {T('Suggestion', 'الاقتراح')} |",
          "|---|---|---|---|"]
    for c in q["checks"]:
        name, detail, sugg = c["check"], c["detail"], c["suggestion"]
        if lang == "ar":
            name, detail, sugg = _checks_ar(c)
        md.append(f"| {'⚠️' if c['status'] == 'WARN' else '✅'} | {name} | {detail} | {sugg} |")
    return "\n".join(md)


def _checks_ar(c):
    """Arabic wording of a quality check (numbers re-used from the English detail)."""
    import re
    nums = re.findall(r"\d+(?:\.\d+)?", c["detail"])
    v = c["value"]
    try:
        n = c["check"]
        if n == "satellite data gap":
            return ("فجوة في صور القمر", f"مفيش صور لمدة {v} يوم، ومفيش أي زوج صور بيربط قبلها ببعدها. الحركة وقتها مش معروفة، "
                    "والسرعة طويلة المدى والإزاحة الكلية غالباً أقل من الحقيقي.", "احسب السرعة والتصنيف قبل الفجوة وبعدها كل واحد لوحده (L9).")
        if n == "ML results behind radar data":
            return ("نتايج الموديل أقدم من بيانات الرادار", f"بيانات الرادار وصلت لـ {v}، والموديل لسه ما اشتغلش عليها.",
                    "شغّل الـ workflow بتاع InSAR-Subsidence-ML.")
        if n == "buildings per radar pixel":
            return ("عدد المباني لكل نقطة رادار", f"{nums[0]} مبنى بيتشاركوا {nums[1]} نقطة رادار (≈80 م).",
                    "استخدم HyP3 looks 10x2 (≈40 م) أو 5x1 (≈20 م). شوف القيد L1.")
        if n == "nearest_fallback share":
            return ("نسبة المباني بنقطة مستعارة", f"{nums[0]}% من المباني استلفت نقطة رادار من مسافة لحد {nums[1]} م.",
                    "دقة أعلى (L1).")
        if n == "P1/P2 decided by speed rule only":
            return ("P1/P2 متحددين بقاعدة السرعة بس", f"{nums[0]} من {nums[1]} مبنى P1/P2 درجة الموديل بتاعتهم أقل من 0.35.",
                    "اعرض التصنيف بالقواعد والتصنيف بالموديل كل واحد لوحده، وبرّر الحدود (L4).")
        if n == "tilt features constant":
            return ("خصائص الميل ثابتة", "خصائص الميل والهبوط المتفاوت مالهاش أي معلومة لأن كل مبنى عليه نقطة واحدة.",
                    "محتاجين نقطتين على الأقل لكل مبنى عشان نحسب الميل (L1).")
        if n == "MintPy velocity vs time-series trend":
            return ("سرعة MintPy مقابل اتجاه السلسلة الزمنية", f"وسيط الفرق (vel_mean − trend_vel) = {v} مم/سنة.",
                    "طلّع السرعة والسلسلة الزمنية من نفس ملف MintPy؛ deramp = no (L3).")
        if n == "same reference across clusters":
            refs = "، ".join(f"{k}: {d}" for k, d in v.items()) if isinstance(v, dict) else str(v)
            return ("نفس المرجع في كل المناطق", f"تواريخ مرجع مختلفة ({refs}) يعني تشغيلات MintPy منفصلة.",
                    "تشغيل MintPy واحد لكل المناطق (L2).")
    except Exception:
        pass
    return c["check"], c["detail"], c["suggestion"]
