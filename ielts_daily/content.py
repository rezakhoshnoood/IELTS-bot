"""Alternating, versioned daily lessons with a non-recycling topic ledger."""
import hashlib
import json
import logging
import random
import re
from datetime import date

from .ai import AIError
from .curriculum import CHART_TOPICS, ESSAY_TOPICS
from .formatting import plain_text, render_messages

LOG = logging.getLogger(__name__)
EPOCH = date(2026, 12, 1)  # Task 2, Task 1, Task 2 ...; stable across restarts/time zones.
SCHEMA = 2
HEADINGS = ["Structure", "Task Achievement", "Grammar", "Cohesion", "Common mistakes", "Practice"]
VOCABULARY = [
    ("a marked difference", "a clearly noticeable contrast"),
    ("account for", "represent a share or explain a result"),
    ("by contrast", "used to introduce a difference"),
    ("a practical alternative", "another realistic option"),
    ("remain relatively stable", "change very little"),
    ("targeted support", "assistance directed at a specific need"),
    ("opportunity cost", "the benefit lost by choosing another option"),
    ("a qualified position", "an opinion with stated limits"),
    ("allocate resources", "distribute money, time or materials"),
    ("a balanced approach", "a method considering competing needs"),
]
LEGACY_TOPICS = ["free university tuition", "public transport versus new roads", "employer health programmes",
                 "social media hours by age", "public transport use by age", "physical activity by age"]


class ContentUnavailable(ValueError):
    """Fail visibly instead of silently sending a repeated lesson."""


def word_count(text):
    return len(text.split())


def task_for(day):
    if day < EPOCH:
        raise ValueError("Daily curriculum starts on 2026-12-01")
    return 2 if (day - EPOCH).days % 2 == 0 else 1


def slot_for(day):
    task_for(day)
    return (day - EPOCH).days // 2


def _atomic_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _fingerprint(text):
    return hashlib.sha256(" ".join(re.findall(r"[a-z0-9]+", text.lower())).encode()).hexdigest()


STOP_WORDS = set("a an the of on in at to for from and or by with some people believe think should "
                 "that this is are be governments introduce policy extent do you agree disagree "
                 "chart shows summarise information selecting reporting main features make comparisons "
                 "where relevant percentage adults households different using types between".split())


def _similar(a, b):
    a = set(re.findall(r"[a-z]+", a.lower())) - STOP_WORDS
    b = set(re.findall(r"[a-z]+", b.lower())) - STOP_WORDS
    return bool(a and b) and len(a & b) / len(a | b) >= .78


def _unique(lesson, history):
    for previous in history:
        if previous["date"] == lesson["date"]:
            continue
        if (_fingerprint(lesson["topic"]) == _fingerprint(previous["topic"]) or
                _similar(lesson["topic"], previous["topic"]) or
                _fingerprint(lesson["prompt"]) == previous["prompt_hash"] or
                _similar(lesson["prompt"], previous["prompt"]) or
                _fingerprint(lesson["answer"]) == previous["answer_hash"]):
            raise ContentUnavailable("Duplicate topic/question/answer rejected; no repeated sample sent")


def _plan(day, tutor, history, *, require_ai=False):
    task, index = task_for(day), slot_for(day)
    bank = ESSAY_TOPICS if task == 2 else CHART_TOPICS
    if index < len(bank):
        return bank[index]
    if not tutor:
        raise ContentUnavailable("Fresh offline topics exhausted. Set COARENA_API_KEY or extend the curriculum; "
                                 "previous topics will not be recycled.")
    known = LEGACY_TOPICS + [t[0] for t in ESSAY_TOPICS] + [t[0] for t in CHART_TOPICS]
    known += [entry["topic"] for entry in history]
    fields = ("topic, policy (a gerund phrase), benefit (one sentence), example (one concrete sentence), "
              "concern (one sentence), safeguard (one sentence)" if task == 2 else
              "topic, measure (a plural noun phrase describing a percentage of people), "
              "groups (five distinct category labels, maximum 24 characters each)")
    for _ in range(1 if require_ai else 3):
        try:
            plan = tutor.complete([{"role": "system", "content": "Design a genuinely different IELTS topic as JSON."},
                                   {"role": "user", "content": f"Date {day}; Task {task}. Return fields: {fields}. "
                                    "Everything must be English. No markdown. Avoid ALL these subjects and close "
                                    f"paraphrases: {json.dumps(known)}"}], json_mode=True)
            keys = (["topic", "policy", "benefit", "example", "concern", "safeguard"] if task == 2 else
                    ["topic", "measure", "groups"])
            result = tuple(plan[key] for key in keys)
            if not all(isinstance(v, str) and 3 <= len(v) <= 500 for v in result[:2 if task == 1 else 6]):
                raise ValueError("Invalid topic plan")
            if task == 1:
                groups = result[2]
                if (not isinstance(groups, list) or len(groups) != 5 or
                        any(not isinstance(g, str) or not 1 <= len(g) <= 24 for g in groups) or
                        len(set(groups)) != 5):
                    raise ValueError("Invalid categories")
            if any(_similar(result[0], old) for old in known):
                raise ValueError("Repeated topic")
            candidate = fallback_lesson(day, result)
            validate_lesson(candidate, day)
            _unique(candidate, history)
            return result
        except AIError:
            if require_ai:
                raise
            LOG.warning("Fresh topic plan unavailable; retrying")
        except (ValueError, TypeError, KeyError, AttributeError):
            if require_ai:
                raise AIError("Coarena returned an invalid topic", code="invalid_response") from None
            LOG.warning("Fresh topic plan invalid or duplicate; retrying")
    raise ContentUnavailable("Could not create a valid fresh topic. No old sample was sent; retry later.")


def chart_for(day, plan=None):
    if task_for(day) != 1:
        return None
    if plan is None:
        index = slot_for(day)
        if index >= len(CHART_TOPICS):
            raise ContentUnavailable("A new chart topic needs AI after the offline curriculum ends")
        plan = CHART_TOPICS[index]
    topic, measure, groups = plan
    rng = random.Random(f"ielts-v2:{day.isoformat()}")
    old = rng.sample(range(15, 76, 3), 5)
    new = [max(3, min(96, n + rng.choice([-12, -6, 6, 12, 18]))) for n in old]
    if topic in {"Holiday accommodation", "City commuting modes", "University accommodation"}:
        # Mutually exclusive choices must total 100%, unlike multi-select usage rates.
        def distribution(values):
            total = sum(values)
            shares = [n * 100 // total for n in values]
            remainder_order = sorted(range(5), key=lambda i: values[i] * 100 % total, reverse=True)
            for i in remainder_order[:100 - sum(shares)]:
                shares[i] += 1
            return shares
        old, new = distribution(old), distribution(new)
    return {"title": f"{topic} (2020 vs 2025)", "measure": measure, "ylabel": "Percentage (%)",
            "unit": "%", "groups": list(groups), "years": [2020, 2025], "old": old, "new": new}


def _chart_answer(chart):
    groups, a, b = chart["groups"], chart["old"], chart["new"]
    highest = lambda values: " and ".join(g for g, n in zip(groups, values) if n == max(values))  # noqa: E731
    direction = ("All five categories remained unchanged" if a == b else
                 "The figures rose or remained unchanged in every category" if all(y >= x for x, y in zip(a, b)) else
                 "The figures fell or remained unchanged in every category" if all(y <= x for x, y in zip(a, b)) else
                 "Some categories increased, whereas others declined")
    changes = [y - x for x, y in zip(a, b)]
    biggest = max(range(5), key=lambda i: abs(changes[i]))
    leaders = (f"{highest(a)} recorded the highest proportion in both years, maintaining the leading position "
               "among the five categories shown." if highest(a) == highest(b) else
               f"The highest proportion in 2020 was recorded for {highest(a)}, while {highest(b)} "
               "had the largest figure in 2025.")
    joint = " and ".join(groups[i] for i in range(5) if abs(changes[i]) == abs(changes[biggest]))
    return f"""The bar chart compares the percentages of {chart['measure']} across five categories in 2020 and 2025. The figures provide a comparison of participation in each category at two points in time, rather than showing developments throughout the intervening years. All five categories are measured on the same percentage scale.

Overall, {direction[0].lower() + direction[1:]}. {leaders}

In 2020, the figures for {groups[0]}, {groups[1]} and {groups[2]} stood at {a[0]}%, {a[1]}% and {a[2]}%, respectively. The corresponding proportions for {groups[3]} and {groups[4]} were {a[3]}% and {a[4]}%. These values indicate substantial differences between the five categories at the beginning of the period.

By 2025, {groups[0]} accounted for {b[0]}%, compared with {b[1]}% for {groups[1]} and {b[2]}% for {groups[2]}. The remaining two categories, {groups[3]} and {groups[4]}, recorded {b[3]}% and {b[4]}%, respectively. The largest absolute change was {abs(changes[biggest])} percentage points, recorded for {joint}."""


def _essay(plan):
    _, policy, benefit, example, concern, safeguard = plan
    return f"""The idea of {policy} raises important questions about public priorities. Although a universal solution is unlikely to suit every situation, I broadly support this approach when it is carefully implemented. Its value should be judged by practical outcomes rather than attractive promises alone.

One important argument in its favour concerns the benefits available to those directly affected. {benefit} {example} This illustrates how a clear policy can produce useful changes in everyday life, rather than remaining an abstract ambition. Decision makers need to identify who will gain, explain how the proposal will work and provide the resources required to sustain it over time.

Nevertheless, there are legitimate concerns that supporters must address. {concern} Ignoring such difficulties would weaken the case for reform and could create avoidable resentment among those expected to bear its costs. {safeguard} A limited trial would also allow practical problems to emerge before a wider commitment was made. If evaluation revealed serious disadvantages, the policy could then be adjusted instead of being expanded automatically.

In conclusion, I favour this proposal, but only as part of a realistic and accountable strategy. The potential benefits justify serious consideration, while the possible drawbacks require careful safeguards. Authorities should establish clear objectives, monitor outcomes and remain willing to revise their approach when reliable evidence shows that improvements are needed."""


def _analysis(task, plan, answer):
    if task == 1:
        return [
            {"title": "Structure", "body": "P1 paraphrases the chart; P2 gives an overview; P3 reports 2020; "
             "P4 compares 2025 and identifies the largest absolute change."},
            {"title": "Task Achievement", "body": "Both years and all five categories are covered. "
             "The overview identifies directions and leaders. Figures and answer share one synthetic dataset."},
            {"title": "Grammar", "body": "Past simple describes completed years. 'While' contrasts leaders; "
             "'respectively' maps figures to categories in order. A change in percentages is in percentage points."},
            {"title": "Cohesion", "body": "'Overall', 'In 2020' and 'By 2025' organise the report. "
             "The category order stays consistent across the two detail paragraphs."},
            {"title": "Common mistakes", "body": "Do not invent causes, confuse percentages with percentage "
             "points, claim a continuous trend from two observations, or omit the overview."},
            {"title": "Practice", "body": f"Rewrite the overview for {plan[0].lower()} without numbers. "
             "Then compare the largest and smallest changes in one sentence."},
        ]
    policy, example, concern = plan[1], plan[3], plan[4]
    return [
        {"title": "Structure", "body": "P1 states qualified support; P2 develops a benefit and example; "
         "P3 evaluates a drawback and safeguard; P4 restates the conditional position."},
        {"title": "Task Response", "body": f"The position on {policy} remains consistent. "
         f"The example is concrete: {example}"},
        {"title": "Grammar", "body": "'Although' introduces concession. 'If evaluation revealed ..., the policy "
         "could ...' is a second conditional, showing a hypothetical consequence rather than a prediction."},
        {"title": "Cohesion", "body": "'Nevertheless' introduces a genuine counterargument. 'This illustrates' "
         "refers back to the example; 'this proposal' avoids unnecessary repetition."},
        {"title": "Common mistakes", "body": f"Address the drawback, not just advantages: {concern} "
         "Avoid invented statistics and unsupported claims that a policy works for everyone."},
        {"title": "Practice", "body": "Write a paragraph opposing the proposal. Include one reason, a "
         "specific example and a concession. Replace one general claim with a more precise explanation."},
    ]


def fallback_lesson(day, plan=None):
    task, index = task_for(day), slot_for(day)
    if plan is None:
        bank = ESSAY_TOPICS if task == 2 else CHART_TOPICS
        if index >= len(bank):
            raise ContentUnavailable("Fresh offline topics exhausted; no recycling is allowed")
        plan = bank[index]
    chart = chart_for(day, plan) if task == 1 else None
    prompt = (f"The chart shows the percentage of {chart['measure']} in 2020 and 2025. "
              "Summarise the information by selecting and reporting the main features, "
              "and make comparisons where relevant." if task == 1 else
              f"Some people believe that governments should introduce a policy of {plan[1]}. "
              "To what extent do you agree or disagree?")
    answer = _chart_answer(chart) if task == 1 else _essay(plan)
    return {"schema": SCHEMA, "date": day.isoformat(), "task": task, "topic": plan[0],
            "source": "Numerical practice template; synthetic data." if task == 1 else
                      "Offline topic-specific practice template; unofficial model.",
            "chart": chart, "prompt": prompt, "answer": answer,
            "analysis": _analysis(task, plan, answer),
            "vocabulary": [{"phrase": p, "meaning": m} for p, m in VOCABULARY]}


def validate_lesson(lesson, day):
    task = task_for(day)
    if lesson.get("schema") != SCHEMA or lesson.get("date") != day.isoformat() or lesson.get("task") != task:
        raise ValueError("Incorrect lesson schema, date or alternating task")
    for field in ("topic", "source", "prompt", "answer"):
        if not isinstance(lesson.get(field), str) or not lesson[field].strip():
            raise ValueError(f"Missing {field}")
    low, high = (150, 190) if task == 1 else (250, 290)
    if not low <= word_count(lesson["answer"]) <= high or len(lesson["answer"].split("\n\n")) != 4:
        raise ValueError("Incorrect answer word count or paragraph count")
    if task == 1:
        chart = lesson.get("chart")
        if not isinstance(chart, dict) or chart.get("years") != [2020, 2025] or chart.get("unit") != "%":
            raise ValueError("Invalid chart")
        for key in ("old", "new"):
            values = chart.get(key)
            if not isinstance(values, list) or len(values) != 5 or any(type(n) is not int or not 0 <= n <= 100
                                                                     for n in values):
                raise ValueError("Invalid numerical data")
        groups = chart.get("groups")
        if (not isinstance(groups, list) or len(groups) != 5 or
                any(not isinstance(g, str) or not 1 <= len(g) <= 24 for g in groups) or len(set(groups)) != 5):
            raise ValueError("Invalid chart categories")
        if lesson["answer"] != _chart_answer(chart):
            raise ValueError("Chart and answer must use the verified numerical template")
    elif lesson.get("chart") is not None:
        raise ValueError("Task 2 must not contain a chart")
    sections = lesson.get("analysis")
    if (not isinstance(sections, list) or len(sections) != 6 or any(
        not isinstance(s, dict) or not all(isinstance(s.get(k), str) and s[k].strip() for k in ("title", "body"))
        for s in sections
    )):
        raise ValueError("Six structured analysis sections required")
    expected = HEADINGS.copy()
    expected[1] = "Task Achievement" if task == 1 else "Task Response"
    if [s["title"] for s in sections] != expected:
        raise ValueError("Required analysis headings missing")
    vocab = lesson.get("vocabulary")
    if (not isinstance(vocab, list) or len(vocab) != 10 or any(
        not isinstance(v, dict) or not all(isinstance(v.get(k), str) and v[k].strip() for k in ("phrase", "meaning"))
        for v in vocab
    )):
        raise ValueError("Exactly ten vocabulary entries required")
    prose = json.dumps(lesson, ensure_ascii=False)
    if re.search(r"[\u0600-\u06ff]", prose):
        raise ValueError("Daily content must be English")
    render_messages(lesson)  # Both messages must fit as complete, independently valid HTML messages.


def get_lesson(day, directory, tutor=None, *, require_ai=False):
    # CLI sends and the listener may share this volume on Linux/Docker.
    # Hold a process-wide filesystem lock through generation and ledger updates.
    import fcntl
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".content.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _get_lesson_locked(day, directory, tutor, require_ai=require_ai)


def _get_lesson_locked(day, directory, tutor=None, *, require_ai=False):
    if require_ai and tutor is None:
        raise AIError("Coarena is required for this lesson", code="missing_key")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"v2-lesson-{day.isoformat()}.json"
    ledger_path = directory / "topic-history-v2.json"
    try:
        history = json.loads(ledger_path.read_text()) if ledger_path.exists() else []
        if not isinstance(history, list):
            raise ValueError("Invalid ledger")
        for entry in history:
            if not all(isinstance(entry[k], str) for k in ("date", "topic", "prompt", "prompt_hash", "answer_hash")):
                raise ValueError("Invalid ledger entry")
    except (ValueError, TypeError, KeyError):
        raise ContentUnavailable("Topic history is corrupt; restore it before sending to avoid repetitions") from None
    result = None
    if path.exists():
        try:
            cached = json.loads(path.read_text())
            validate_lesson(cached, day)
            _unique(cached, history)
            result = cached
        except (ValueError, TypeError, KeyError, AttributeError):
            LOG.warning("Invalid current lesson cache; rebuilding from today's topic")
    rebuild = result is None
    if rebuild:
        plan = _plan(day, tutor, history, require_ai=require_ai)
        result = fallback_lesson(day, plan)
        validate_lesson(result, day)
        _unique(result, history)
    if rebuild or require_ai:
        # Interactive clicks always contact Coarena; daily cached/offline behavior is unchanged.
        # Task 1 keeps its numerically verified answer, with AI analysis and vocabulary only.
        if tutor and (result["task"] == 2 or require_ai):
            for _ in range(1 if require_ai else 3):
                try:
                    fields = ("answer (250-290 whitespace-separated words, four paragraphs separated by "
                              "two newlines), " if result["task"] == 2 else "")
                    generated = tutor.complete([
                        {"role": "system", "content": "Write accurate English IELTS teaching content as JSON."},
                        {"role": "user", "content": "Improve this exact question's teaching content. "
                         "Do not change the topic, question or numerical data. Return only " + fields +
                         "analysis (six title/body objects with exactly the supplied headings) and "
                         "vocabulary (ten phrase/meaning objects). For Task 1, do not return or rewrite "
                         "the verified numerical answer. Aim at advanced writing without guaranteeing a band. "
                         "Question + answer and analysis + vocabulary must each fit 3900 UTF-16 characters. "
                         "Keep analysis concise, specific and entirely English; plain text fields, no markup. "
                         + json.dumps(result)}
                    ], json_mode=True)
                    candidate = dict(result)
                    for key in (("answer", "analysis", "vocabulary") if result["task"] == 2 else
                                ("analysis", "vocabulary")):
                        candidate[key] = generated[key]
                    candidate["source"] = ("AI-written Coarena model and analysis; unofficial, review critically."
                                           if result["task"] == 2 else
                                           "Coarena analysis; verified numerical template with synthetic data.")
                    validate_lesson(candidate, day)
                    _unique(candidate, history)
                    result = candidate
                    break
                except AIError:
                    if require_ai:
                        raise
                    LOG.warning("AI unavailable; retrying before today's offline template")
                except (ValueError, TypeError, KeyError, AttributeError):
                    if require_ai:
                        raise AIError("Coarena returned an invalid lesson", code="invalid_response") from None
                    LOG.warning("AI lesson invalid; retrying before today's offline template")
        validate_lesson(result, day)
        _unique(result, history)
        _atomic_json(path, result)
    entry = {"date": result["date"], "topic": result["topic"], "prompt": result["prompt"],
             "prompt_hash": _fingerprint(result["prompt"]), "answer_hash": _fingerprint(result["answer"])}
    _atomic_json(ledger_path, [h for h in history if h["date"] != result["date"]] + [entry])
    return result


def vocabulary_text(lesson):
    return "Vocabulary — " + lesson["date"] + "\n\n" + "\n".join(
        f"{i}. {v['phrase']} — {v['meaning']}" for i, v in enumerate(lesson["vocabulary"], 1))


def render_lesson(lesson):
    return "\n\n---\n\n".join(plain_text(message) for message in render_messages(lesson))
