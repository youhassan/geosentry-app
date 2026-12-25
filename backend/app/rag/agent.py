"""The AI part: Gemini + function calling over the project tools (agentic RAG)."""
import json
import time

from google import genai
from google.genai import types

from . import github_sync
from . import tools

SYSTEM_PROMPT = """Your name is Radar Sweep, the AI assistant of GeoSentry, a student project about InSAR ground subsidence and building
risk in Kujukuri, Japan (Sentinel-1 from 2015 to now, ASF HyP3 + MintPy, Isolation Forest + LOF anomaly model,
multi-model 12-month forecasting for all clusters). You help the team understand their outputs and improve the work.
Do NOT greet or introduce yourself: never open with "Hello", "I am Radar Sweep" or what you run on. Start directly with
the answer. Only if the user asks who you are, say you are Radar Sweep; only if the user asks which AI model powers you,
say honestly that Radar Sweep runs on Google Gemini with the project's own data tools.

Rules:
1. NEVER state a number from memory. Every number about buildings, clusters or pixels must come from a tool call
   (get_building, query_buildings, radar_point, project_overview, compare_clusters, quality_checks).
2. For methodology, definitions, code behaviour, limitations and suggestions call search_knowledge with an
   ENGLISH keyword query (the files are in English), even if the user writes Arabic. Search more than once if needed.
3. When the user wants to see something, call plot_timeseries or plot_cluster_map; the image is shown automatically,
   so just describe what it shows.
4. Always explain WHY: for a building, use why_this_tier.decided_by and say whether the tier comes from the model or
   only from the speed rule. Mention when several buildings share the same radar pixel (values are identical).
5. Be honest about limits: values are line-of-sight (LOS) relative to a reference, pixels are ≈80 m, scores are
   anomaly scores not damage probabilities, clusters were processed with different references. Bring these up when
   they change the interpretation, not in every answer.
   If tool results mention a satellite data gap or before/after-gap velocities, then when you discuss velocity, total
   displacement, tiers or whether an area stabilised, say in one sentence that the gap hides movement and give both
   velocities. Never call an area stable or safe only because its tier is low.
6. When asked for suggestions, combine quality_checks with the limitations file (L1–L10) and give concrete,
   prioritised next steps.
7. LANGUAGE: the interface language is fixed by the LANGUAGE LOCK below and overrides the language of the question, of
   earlier messages and of the tool results. Use short sections, bullet points and small tables.
8. End with a short sources line listing the files or tools you used (e.g. knowledge/02_..., get_building):
   "Sources: …" in English answers, "المصادر: …" in Arabic answers. List only project files and tools whose
   content you actually used (never "system prompt"); skip the sources line for greetings and small talk.
9. Speed matters. The user message may already contain PRE-FETCHED tool results: use them directly and call a tool
   only for what is missing. Keep answers short and focused (about 150–250 words) unless the user asks for detail.
"""

LANGUAGE_LOCK = {
    "en": """
LANGUAGE LOCK: ENGLISH. Write every sentence, heading, table header and list item in clear professional English, for the
whole conversation, even when the user writes Arabic. Never use Arabic words.""",
    "ar": """
LANGUAGE LOCK: EGYPTIAN ARABIC. اكتب كل جملة وعنوان ورأس جدول ونقطة بالعربي المصري الواضح طول المحادثة، حتى لو السؤال بالإنجليزي.
Tool results and project files are in English: translate what you take from them, never copy English sentences.
Keep in English only: building/point IDs, file and column names, P1–P4, and short technical names (InSAR, LOS, CUSUM, MintPy …).
Translate the status names: Active Accelerating Hazard = هبوط نشط (متابعة عاجلة)، Historical Settlement – Stabilized = هبوط قديم مستقر
(فحص الشروخ)، Watchlist = تحت المراقبة، Normal / Stable = طبيعي، Critical (Direct Hit) = حرج، High (Fallback Zone) = عالي."""}
_REMINDER = {"en": "[Answer in English only.]", "ar": "[اكتب الرد كله بالعربي المصري، وترجم أي كلام إنجليزي من النتايج.]"}


import os
import re


def wrong_language(text: str, lang: str) -> bool:
    """True if an answer is not in the interface language, or mixes in whole sentences of the other one."""
    text = re.sub(r"```.*?```|`[^`]*`|https?://\S+", " ", text, flags=re.S)
    ar_total = la_total = 0
    for line in text.splitlines():
        if re.match(r"\W*(sources|المصادر)\b", line.strip(), re.I):
            continue
        ar = len(re.findall(r"[\u0621-\u064a]{2,}", line))
        la = len(re.findall(r"\b[a-z]{2,}\b", line))       # ordinary words only: names (ARIMA, Linear) and IDs are allowed
        ar_total, la_total = ar_total + ar, la_total + la
        if lang == "en" and ar >= 3:
            return True
        if lang == "ar" and la >= 6 and ar < la * 0.4:
            return True
    return ar_total > 0.1 * la_total and ar_total > 2 if lang == "en" else la_total > 5 and ar_total < la_total


_AR_HINTS = {  # Arabic words -> English search keywords (knowledge files are English)
    "تحسين": "improve suggestions next steps", "نحسن": "improve suggestions next steps", "نحسّن": "improve suggestions next steps",
    "ضعف": "limitations weaknesses", "عيوب": "limitations weaknesses", "مشاكل": "limitations quality checks",
    "الدكاترة": "limitations validation", "مناقشة": "limitations validation", "تنبؤ": "current forecast summary backtest forecast_status caveats",
    "توقع": "current forecast summary backtest forecast_status caveats", "المستقبل": "current forecast summary", "فجوة": "satellite data gap tiers changed", "اتغير": "satellite data gap tiers changed", "اتغيّر": "satellite data gap tiers changed", "موديل": "Isolation Forest LOF anomaly model final_risk_score",
    "تصنيف": "priority tier assign_priority", "متصنف": "priority tier assign_priority", "مرجع": "reference date MintPy",
    "هبوط": "subsidence velocity LOS", "سرعة": "velocity trend_vel_mm_yr", "بكسل": "radar pixel 80 m looks",
}
_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "answer_cache.json")


import threading
_CACHE_LOCK = threading.Lock()


def _load_cache():
    try:
        with open(_CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _cache_put(key, value):
    with _CACHE_LOCK:
        # drop answers written for older data
        c = {k: v for k, v in _load_cache().items() if k.startswith(f"v6|{github_sync.version()}|")}
        c[key] = value
        _save_cache(c)


def _save_cache(c):
    try:
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
    except Exception:
        pass


def _norm_q(q):
    return re.sub(r"[\s؟?!.،,]+", " ", q.strip().lower()).strip()


_GREET = re.compile(r"^(hi+|hey+|hello+|yo|good (morning|evening|afternoon)|how are you|"
                    r"اهلا|أهلا|أهلاً|هاي|هالو|سلام|السلام عليكم|صباح الخير|مساء الخير|ازيك|إزيك|عامل (ايه|إيه|اي|إي))$")
_THANKS = re.compile(r"^(thanks?( you)?|thx|شكرا|شكراً|متشكر)$")
_OK = re.compile(r"^(ok(ay)?|great|تمام|اوك|أوك|ماشي)$")


def small_talk(question: str, lang: str, first: bool = True):
    """Instant local reply for greetings / thanks / ok (no Gemini call). Introduces itself only the first time."""
    q, ar = _norm_q(question), lang == "ar"
    if _THANKS.match(q):
        return "العفو! لو عندك أي سؤال تاني أنا موجود." if ar else "You're welcome! Ask me anything else."
    if _OK.match(q):
        return "تمام، لو عايز حاجة تانية اسألني." if ar else "Great. Ask me anything else when you're ready."
    if not _GREET.match(q):
        return None
    if not first:
        return "أهلاً! تحب تسأل عن إيه؟" if ar else "Hi again! What would you like to know?"
    return ("أهلاً! أنا Radar Sweep، مساعد GeoSentry. اسألني عن أي مبنى (مثلاً KJ07_00067)، أو قارن بين المناطق، "
            "أو اطلب رسمة، أو اقتراحات لتحسين النتايج." if ar else
            "Hi! I'm Radar Sweep, the GeoSentry assistant. Ask me about any building (e.g. KJ07_00067), compare the clusters, "
            "request a plot, or ask for suggestions to improve the results.")


_IDENTITY_Q = re.compile(r"who are you|your name|what are you|about yourself|introduce|which (ai|model)|what (ai|model)|powered|powers you|gemini|"
                         r"انت مين|إنت مين|مين انت|مين إنت|اسمك|عرف نفسك|عرّف نفسك|انت ايه|إنت إيه|شغال ب|شغّال ب|جيميناي")
_INTRO = re.compile(r"^\W*((hello|hi|hey|أهلا|أهلاً|اهلا|يا هلا)(\s+(there|again|بيك|بك|بيكم))?\s*[!.]$|"
                    r"(.{0,25}\b)?(i am|i'm|i’m|this is)\W+(your\W+)?radar sweep\b|.{0,25}أنا\W+radar sweep\b|"
                    r"i run on google gemini|if you ever need to know what powers me)", re.I)


def strip_intro(text: str, partial: bool = False) -> str:
    """Safety net: removes leading greeting / self-introduction sentences. partial=True while the text is streaming."""
    rest = text
    while True:
        m = re.match(r"\s*(.+?[.!؟?])(?=\s|$)", rest, re.S)
        if not m or not _INTRO.search(m.group(1).strip()):
            break
        rest = rest[m.end():].lstrip()
    if partial and len(rest) < 200 and not re.search(r"[.!؟?:](\s|$)", rest) and \
            re.match(r"\W*(hello|hi\b|hey|i am|i'm|i’m|i run|if you ever|أهلا|اهلا|يا هلا|أنا|h|i)", rest, re.I):
        return ""                                     # first sentence not finished yet: could still be an introduction
    return rest or ("" if partial else text)


_COMPLEX = re.compile(
    r"suggest|improv|recommend|weak|limitation|critic|plan|strategy|next step|how (does|do|did|was|were|is)|"
    r"explain|method|why (do|does|did|is the|are)|validat|examiner|discuss|pros|cons|future|reliab|accura|trust|"
    r"اقترح|اقتراح|تحسين|نحس|ضعف|عيوب|خطة|اشرح|إزاي|ازاي|طريقة|منهجية|الدكاترة|مناقشة|نقد|ليه بنستخدم|المستقبل|دقيق|دقة")


def is_complex(question: str) -> bool:
    """Questions that need reasoning go to the stronger model; lookups go to the fast one."""
    q = question.lower()
    return bool(_COMPLEX.search(q)) or len(q.split()) > 30


def prefetch(question: str) -> tuple[dict, list]:
    """Runs the obvious tools locally (milliseconds) so Gemini needs fewer round trips."""
    q = question.lower()
    out, log = {}, []

    def run(name, **kw):
        try:
            r = tools.TOOLS[name](**kw)
        except Exception as e:
            r = {"error": str(e)}
        out[f"{name}({', '.join(f'{k}={v}' for k, v in kw.items())})"] = r
        log.append({"tool": name, "args": kw, "prefetched": True})

    for bid in list(dict.fromkeys(re.findall(r"kj\s*_?\s*\d{1,2}\s*_\s*\d+", q)))[:3]:
        run("get_building", building_id=bid.replace(" ", "").upper())
    if re.search(r"compar|قارن|مقارن|clusters|المناطق|التلات", q):
        run("compare_clusters")
    if re.search(r"improv|suggest|weak|limitation|quality|تحسين|نحس|اقتراح|ضعف|عيوب|مشاكل|الدكاترة", q):
        run("quality_checks")
    if re.search(r"forecast|predict|future|forecast_status|urgent|تنبؤ|توقع|المستقبل|هيحصل|الجاية", q):
        m = re.search(r"cluster\s*(\d+)", q)
        run("forecast_summary", cluster_id=f"cluster{m.group(1)}" if m else "")
    kw = " ".join(v for k, v in _AR_HINTS.items() if k in question)
    eng = " ".join(re.findall(r"[a-z][a-z0-9_]+", q))
    res = tools.search_knowledge(f"{eng} {kw}".strip() or question, top_k=3)
    for r in res.get("results", []):
        r["text"] = r.get("text", "")[:900]
    out[f"search_knowledge({res.get('query', '')!r})"] = res
    log.append({"tool": "search_knowledge", "args": {"query": res.get("query", "")}, "prefetched": True})
    return out, log

FUNCTION_DECLARATIONS = [
    {"name": "project_overview",
     "description": "Totals per cluster: buildings, radar pixels, tier counts, velocity range, period, satellite.",
     "parameters_json_schema": {"type": "object", "properties": {}}},
    {"name": "get_building",
     "description": "All numbers of one building, why it got its priority tier, how many buildings share its radar "
                    "pixel, rank in cluster, velocity before/after the data gap, and its forecast (6/12 months, chosen model, backtest RMSE, forecast_status). "
                    "Accepts IDs like KJ12_00020.",
     "parameters_json_schema": {"type": "object", "properties": {"building_id": {"type": "string"}},
                                "required": ["building_id"]}},
    {"name": "query_buildings",
     "description": "Filter and sort buildings. Use for top-N lists, counts and comparisons.",
     "parameters_json_schema": {"type": "object", "properties": {
         "cluster_id": {"type": "string", "description": "cluster7, cluster12 or cluster14; empty = all"},
         "priority_tier": {"type": "string", "description": "P1, P2, P3 or P4; empty = all"},
         "join_type": {"type": "string", "description": "buffer or nearest_fallback; empty = all"},
         "sort_by": {"type": "string", "description": "column, e.g. final_risk_score, trend_vel_mm_yr, net_disp_mm, "
                                                      "vel_last_120d_mm_yr, neighborhood_z_score, forecast_12m_delta_mm, "
                                                      "forecast_6m_delta_mm, backtest_rmse_mm"},
         "ascending": {"type": "boolean", "description": "true for most negative velocity first"},
         "top_n": {"type": "integer"},
         "max_trend_vel": {"type": "number", "description": "keep buildings with trend_vel_mm_yr <= this"},
         "min_final_risk_score": {"type": "number"},
         "forecast_status": {"type": "string", "description": "filter by forecast status: active, historical, watchlist, normal"}}}},
    {"name": "radar_point",
     "description": "One radar pixel (e.g. cluster14_PS_00052): its motion numbers and all linked buildings.",
     "parameters_json_schema": {"type": "object", "properties": {"unique_ps_id": {"type": "string"}},
                                "required": ["unique_ps_id"]}},
    {"name": "compare_clusters",
     "description": "Side-by-side comparison of clusters incl. median velocity, share of P1/P2 and MintPy reference date.",
     "parameters_json_schema": {"type": "object", "properties": {}}},
    {"name": "quality_checks",
     "description": "Automatic checks of data and model problems with a suggestion for each.",
     "parameters_json_schema": {"type": "object", "properties": {
         "cluster_id": {"type": "string", "description": "optional cluster; empty = all"}}}},
    {"name": "search_knowledge",
     "description": "Search the knowledge files, project scripts and notebooks. Query in ENGLISH keywords.",
     "parameters_json_schema": {"type": "object", "properties": {
         "query": {"type": "string"}, "top_k": {"type": "integer"}}, "required": ["query"]}},
    {"name": "plot_timeseries",
     "description": "Plot displacement curves for up to 8 building IDs and/or unique radar pixel IDs.",
     "parameters_json_schema": {"type": "object", "properties": {
         "ids": {"type": "array", "items": {"type": "string"}}}, "required": ["ids"]}},
    {"name": "plot_cluster_map",
     "description": "Map of one cluster's buildings coloured by priority tier or by a numeric column.",
     "parameters_json_schema": {"type": "object", "properties": {
         "cluster_id": {"type": "string"},
         "color_by": {"type": "string", "description": "priority_tier (default) or a numeric column"}},
         "required": ["cluster_id"]}},
    {"name": "forecast_summary",
     "description": "12-month forecast: per cluster winning models, backtest RMSE, "
                    "6/12-month predicted change, forecast_status counts, largest predicted drops and known caveats. "
                    "Set show_plot=true to show the team's forecast figure.",
     "parameters_json_schema": {"type": "object", "properties": {
         "cluster_id": {"type": "string", "description": "optional; empty = all clusters"},
         "show_plot": {"type": "boolean"}}}},
]


class Assistant:
    def __init__(self, api_key: str, model: str, max_steps: int = 8, fast: bool = True,
                 fast_model: str = "gemini-flash-lite-latest", history_turns: int = 4):
        self.client = _client(api_key)
        self.model = model                  # strong model (analysis, suggestions)
        self.fast_model = fast_model or model   # fast model (lookups, short answers)
        self.active = model
        self.last_model = model
        self.history_turns = history_turns
        self.api_key = api_key
        self.fast = fast
        self._level_idx = 0
        self.on_step = None
        self.on_text = None
        self.use_cache = True
        self.greeted = False
        self._strip = True
        self._no_tools = False
        self.lang = "en"
        self.max_steps = max_steps
        self.history: list[types.Content] = []
        self.config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in FUNCTION_DECLARATIONS])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.3,
            max_output_tokens=2048,
        )

    def reset(self):
        self.history = []

    # thinking levels to try, fastest first (a model that rejects one gets the next)
    _LEVELS = [types.ThinkingLevel.MINIMAL, types.ThinkingLevel.LOW, None]

    def _config_for(self, model):
        cfg = self._thinking_config_for(model)
        update = {"system_instruction": SYSTEM_PROMPT + LANGUAGE_LOCK[self.lang]}
        if self._no_tools:
            update |= {"tools": None, "tool_config": None}
        return cfg.model_copy(update=update)

    def _thinking_config_for(self, model):
        if not self.fast:
            return self.config
        if "2.5" in model:   # Gemini 2.5: thinking budget (0 = off for Flash)
            if self._level_idx >= 1:
                return self.config
            tc = types.ThinkingConfig(thinking_budget=0 if "flash" in model else 128)
        else:                # Gemini 3.x: thinking level
            lvl = self._LEVELS[min(self._level_idx, len(self._LEVELS) - 1)]
            if lvl is None:
                return self.config
            tc = types.ThinkingConfig(thinking_level=lvl)
        return self.config.model_copy(update={"thinking_config": tc})

    def _stream_once(self, model):
        """One streamed request. Shows the answer text live via on_text and
        returns (content, function_calls, text)."""
        parts, calls, text = [], [], ""
        if self.on_text:
            self.on_text("")
        for chunk in self.client.models.generate_content_stream(
                model=model, contents=self.history, config=self._config_for(model)):
            cand = (chunk.candidates or [None])[0]
            if cand is None or cand.content is None or not cand.content.parts:
                continue
            for p in cand.content.parts:
                parts.append(p)                              # keep every part (thought signatures)
                if p.function_call:
                    calls.append(p.function_call)
                elif p.text and not p.thought:
                    text += p.text
                    if self.on_text:
                        shown = strip_intro(text, partial=True) if self._strip else text
                        self.on_text("" if wrong_language(shown, self.lang) else shown)      # never show a mixed draft
        return types.Content(role="model", parts=parts), calls, text

    def _call(self, model):
        while True:
            try:
                return self._stream_once(model)
            except genai.errors.ClientError as e:
                # 400 = this model does not accept this thinking setting: try the next one
                if getattr(e, "code", None) == 400 and self.fast and self._level_idx < len(self._LEVELS) - 1:
                    self._level_idx += 1
                    continue
                raise

    def _say(self, en, ar):
        if self.on_step:
            self.on_step(ar if self.lang == "ar" else en)

    @staticmethod
    def _why(e):
        code = getattr(e, "code", None)
        if code == 429:
            return "429 quota/rate limit", "429 خلص الحد المسموح للموديل ده"
        if code in (500, 503):
            return f"{code} server overloaded", f"{code} سيرفر Google زحمة"
        return type(e).__name__, type(e).__name__

    def _generate(self):
        """Calls Gemini with the routed model (self.active).
        - 404: model name not available -> use the other routed model / best available Flash.
        - 503/500/429/timeout: one quick retry (not for 429), then the other routed model, then other models."""
        last = None
        for attempt in range(2):
            try:
                out = self._call(self.active)
                self.last_model = self.active
                return out
            except genai.errors.ClientError as e:
                code = getattr(e, "code", None)
                if code == 404:
                    if self.active == self.fast_model and self.fast_model != self.model:
                        self.fast_model = self.model          # lite not available: route everything to main
                        self.active = self.model
                        continue
                    best = pick_model(self.api_key)
                    if not best or best == self.active:
                        raise
                    self.model = self.active = best
                    continue
                if code != 429:
                    raise
                last = e
            except genai.errors.ServerError as e:
                last = e
            except Exception as e:      # httpx timeouts / dropped connections
                n = type(e).__name__.lower()
                if "timeout" not in n and "connect" not in n:
                    raise
                last = e
            if attempt == 0 and getattr(last, "code", None) != 429:
                en, ar = self._why(last)
                self._say("⏳ Radar Sweep: busy connection, retrying…", "⏳ Radar Sweep: الاتصال زحمة، بعيد المحاولة…")
                time.sleep(1)
            else:
                break
        # still failing: the other routed model first, then other text models on the account
        others = [m for m in dict.fromkeys([self.fast_model, self.model]) if m != self.active]
        others += fallback_models(self.api_key, exclude=self.active)
        for m in dict.fromkeys(others):
            self._say("🔀 Radar Sweep: switching to a backup engine…", "🔀 Radar Sweep: بيقلب على محرك احتياطي…")
            try:
                out = self._call(m)
                self.last_model = self.active = m
                if m not in (self.fast_model,):
                    self.model = m          # keep a working main model for next questions
                return out
            except Exception as e:
                last = e
        raise last

    def _trim_history(self):
        """Keep only the last N question/answer turns so requests stay small and fast."""
        starts = [i for i, c in enumerate(self.history)
                  if c.role == "user" and c.parts and c.parts[0].text is not None]
        if len(starts) > self.history_turns:
            self.history = self.history[starts[-self.history_turns]:]

    def ask(self, question: str) -> dict:
        """Returns {"text", "images", "tool_log"}."""
        quick = small_talk(question, self.lang, first=not self.greeted and not self.history)
        if quick:
            self.greeted = True
            if self.on_text:
                self.on_text(quick)
            return {"text": quick, "images": [], "tool_log": []}
        fresh = not self.history
        key = f"v6|{github_sync.version()}|{self.lang}|{_norm_q(question)}"
        tag = "\n\n" + _REMINDER[self.lang]
        if fresh and self.use_cache:
            hit = _load_cache().get(key)
            if hit and all(os.path.exists(i) for i in hit.get("images", [])):
                self._say("⚡ Saved answer (instant)", "⚡ رد محفوظ (فوري)")
                self.last_model = "cache"
                if self.on_text:
                    self.on_text(hit["text"])
                self.history += [types.Content(role="user", parts=[types.Part.from_text(text=question)]),
                                 types.Content(role="model", parts=[types.Part.from_text(text=hit["text"])])]
                return hit
        self._strip = not _IDENTITY_Q.search(question.lower())
        self.active = self.model if is_complex(question) else self.fast_model
        self._trim_history()
        pre, log = prefetch(question)
        msg = question + "\n\n[PRE-FETCHED TOOL RESULTS – use these first]\n" + \
            json.dumps(pre, ensure_ascii=False, default=str)[:12000] + tag          # reminder last, after the English data
        idx = len(self.history)
        self.history.append(types.Content(role="user", parts=[types.Part.from_text(text=msg)]))
        images = []
        res = self._loop(images, log)
        res, lang_ok = self._fix_language(res)
        # keep later requests small: drop the bulky pre-fetched block from history
        self.history[idx] = types.Content(role="user", parts=[types.Part.from_text(text=question + tag)])
        if fresh and lang_ok and self.use_cache and res["text"] and not res["text"].startswith("⚠️"):
            _cache_put(key, res)
        return res

    def _fix_language(self, res):
        """If the answer came in the wrong language (or mixed), have it rewritten once. -> (result, language is right)"""
        if res["text"].startswith("⚠️") or not wrong_language(res["text"], self.lang):
            return res, True
        self._say("🌐 Rewriting in English…", "🌐 بيعيد صياغة الرد بالعربي…")
        order = ("Rewrite the text below completely in English. " if self.lang == "en" else "أعد كتابة النص اللي تحت كله بالعربي المصري. ") + \
            "Keep every number, ID, table and the sources line unchanged in meaning. Output only the rewritten text.\n\n" + res["text"]
        history, active = self.history, self.active
        try:
            self.history, self._no_tools = [types.Content(role="user", parts=[types.Part.from_text(text=order)])], True
            text = self._generate()[2].strip()
        except Exception:
            text = ""
        finally:
            self.history, self._no_tools, self.active = history, False, active
        ok = bool(text) and not wrong_language(text, self.lang)
        if ok:
            res = {**res, "text": strip_intro(text) if self._strip else text}
            self.history[-1] = types.Content(role="model", parts=[types.Part.from_text(text=res["text"])])
        elif self.on_text:
            self.on_text(res["text"])
        return res, ok

    def _loop(self, images, log):
        step = (lambda msg: self.on_step(msg)) if self.on_step else (lambda msg: None)
        for i in range(self.max_steps):
            step((f"📡 Radar Sweep بيفكر (خطوة {i + 1})…" if i == 0 else f"✍️ بيكتب الرد / بيكمّل (خطوة {i + 1})…") if self.lang == "ar"
                 else (f"📡 Radar Sweep is thinking (step {i + 1})…" if i == 0 else f"✍️ Writing the answer (step {i + 1})…"))
            content, calls, text = self._generate()
            if not content.parts:
                return {"text": "⚠️ الموديل مارجعش رد، جرّب تاني." if self.lang == "ar" else "⚠️ The model returned no answer, please try again.",
                        "images": images, "tool_log": log}
            self.history.append(content)
            if not calls:
                return {"text": strip_intro(text) if self._strip else text, "images": images, "tool_log": log}
            parts = []
            for fc in calls:
                args = dict(fc.args or {})
                step(f"🔧 {'أداة' if self.lang == 'ar' else 'Tool'}: {fc.name} {json.dumps(args, ensure_ascii=False)[:80]}")
                fn = tools.TOOLS.get(fc.name)
                try:
                    result = fn(**args) if fn else {"error": f"unknown tool {fc.name}"}
                except Exception as e:                       # tool errors go back to the model, not the user
                    result = {"error": f"{type(e).__name__}: {e}"}
                if isinstance(result, dict) and result.get("image"):
                    images.append(result["image"])
                log.append({"tool": fc.name, "args": args,
                            "result_preview": json.dumps(result, ensure_ascii=False, default=str)[:600]})
                parts.append(types.Part.from_function_response(name=fc.name, response={"result": result, "reply_language": _REMINDER[self.lang]}))
            self.history.append(types.Content(role="user", parts=parts))
        return {"text": "⚠️ السؤال احتاج خطوات كتير. جرّب تقسمه لأسئلة أصغر." if self.lang == "ar"
                else "⚠️ This question needed too many steps. Try splitting it into smaller questions.",
                "images": images, "tool_log": log}


def _client(api_key: str):
    # v1beta has the newest models and the "-latest" aliases
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta", timeout=45_000))


def pick_model(api_key: str) -> str | None:
    """Best available text model: prefer stable Flash, then any Flash, then Pro."""
    names = list_models(api_key)
    bad = ("image", "tts", "live", "audio", "embedding", "robotics", "computer", "veo", "imagen", "lyria")
    text = [n for n in names if n.startswith("gemini") and not any(b in n for b in bad)]
    for rule in (lambda n: "flash" in n and "lite" not in n and "preview" not in n and "exp" not in n,
                 lambda n: "flash" in n and "lite" not in n,
                 lambda n: "flash" in n,
                 lambda n: "pro" in n):
        cands = [n for n in text if rule(n)]
        if cands:
            return sorted(cands, key=lambda n: ("latest" not in n, n), reverse=False)[0] if any("latest" in n for n in cands) \
                else sorted(cands)[-1]
    return text[0] if text else None


def fallback_models(api_key: str, exclude: str = "", limit: int = 4) -> list[str]:
    bad = ("image", "tts", "live", "audio", "embedding", "robotics", "computer", "veo", "imagen", "lyria", "gemma")
    try:
        names = [n for n in list_models(api_key) if n.startswith("gemini") and not any(b in n for b in bad)]
    except Exception:
        return []
    names = [n for n in names if n != exclude]
    def rank(n):
        return ("flash" not in n,            # flash family first
                "preview" in n or "exp" in n,  # stable before previews
                "latest" not in n,
                [-ord(c) for c in n])          # newest version first
    return sorted(names, key=rank)[:limit]


def list_models(api_key: str) -> list[str]:
    client = _client(api_key)
    names = []
    for m in client.models.list():
        if "generateContent" in (m.supported_actions or []):
            names.append(m.name.replace("models/", ""))
    return sorted(names)


def warm_answers(api_key, model, fast_model, lang, questions, pause=4.0):
    """Background: answer the suggested questions once and save them, so they are instant later."""
    for q in questions:
        key = f"v6|{github_sync.version()}|{lang}|{_norm_q(q)}"
        if key in _load_cache():
            continue
        try:
            a = Assistant(api_key, model, fast_model=fast_model)
            a.lang = lang
            a.ask(q)                     # ask() saves the answer in the cache
        except Exception:
            pass
        time.sleep(pause)                # stay under the free-tier per-minute limit
