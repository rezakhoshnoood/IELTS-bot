"""Shared numerical source for chart and model answer; offline lessons are a labelled rotation."""
import copy
import json
import logging
import re
from datetime import date

from .ai import AIError

LOG = logging.getLogger(__name__)
EPOCH = date(2026, 12, 1)

ESSAYS = [
    ("Some people believe that university education should be free for all students. "
     "To what extent do you agree or disagree?", """Whether university tuition should be publicly funded is widely debated. Although universal free access could remove a significant financial barrier, I believe that targeted support is a fairer and more sustainable solution. Governments should guarantee that capable students are not excluded by poverty, rather than paying the fees of every undergraduate.

The strongest argument for free university education is that society benefits from an educated population. Graduates can contribute specialist knowledge, develop new technologies and provide essential public services. Moreover, students from disadvantaged backgrounds may avoid higher education because they fear accumulating debt. If tuition charges were removed, some of these young people would be more willing to apply. Their participation could improve social mobility and allow employers to recruit from a broader pool of talent.

Nevertheless, making tuition free for everyone would involve substantial opportunity costs. Public budgets must also support primary schools, hospitals and transport networks, all of which serve people who may never attend university. Subsidising wealthy families would therefore be difficult to justify, particularly where basic services remain inadequate. A more balanced policy would combine generous means-tested grants with affordable loans whose repayments depend on graduate earnings. Such a system could protect access without transferring the entire cost to taxpayers. Universities would also need stable funding to maintain teaching quality as enrolment increased.

In conclusion, financial circumstances should never prevent a qualified student from studying at university. However, this principle does not require universal free tuition. Carefully targeted assistance would direct limited resources towards those who need them most while preserving funding for other essential services."""),
    ("Some people think governments should invest more in public transport than in building new roads. "
     "To what extent do you agree or disagree?", """Deciding how to allocate transport budgets is a major challenge for governments. While new roads remain necessary in some locations, I largely agree that public transport should receive greater investment, especially in densely populated cities. This approach can improve access to employment while reducing the environmental costs of daily travel.

Reliable buses and trains allow large numbers of people to travel without using private cars. When services are frequent, affordable and well connected, commuters have a practical alternative to driving. This can reduce congestion and make journeys more predictable for those who still need road access, including delivery workers. Public transport also benefits residents who cannot drive or afford a vehicle. For example, an accessible bus route can connect an isolated neighbourhood with schools, hospitals and employment opportunities. These social advantages are unlikely to result from road expansion alone.

However, prioritising public transport should not mean neglecting the road network entirely. Rural communities may be too dispersed to support frequent rail services, and buses themselves require safe, well-maintained roads. Furthermore, poorly planned investment can produce expensive infrastructure that few passengers use. Authorities should therefore study local travel patterns before choosing projects and should coordinate routes, fares and timetables. If new services failed to meet actual needs, their environmental and financial benefits would be limited. Maintenance and modest improvements may consequently be preferable to either major road construction or ambitious rail projects in certain areas.

In conclusion, public transport deserves a larger share of investment in urban areas because it can address both inequality and congestion. Nevertheless, funding decisions should reflect local conditions, with sufficient resources reserved for essential road maintenance and rural connections."""),
    ("Some people believe employers should help their workers stay physically healthy. "
     "Others think this is solely an individual's responsibility. Discuss both views and give your opinion.",
     """There is disagreement over whether employers should support workers' physical health or leave this entirely to individuals. Personal choices clearly matter, but working conditions also shape the opportunities people have to exercise and recover. I therefore believe responsibility should be shared, with employers creating supportive conditions rather than controlling private behaviour.

Those who emphasise individual responsibility argue that adults are best placed to decide how they live. Employees have different preferences, medical needs and family commitments, so a single workplace fitness programme may not suit everyone. Furthermore, an employer cannot determine what staff eat or how they spend their evenings. Workers must ultimately choose whether to exercise regularly and seek appropriate medical advice. Requiring businesses to manage every aspect of health could also impose unreasonable costs on small firms with limited resources.

Nevertheless, employers influence a substantial part of their employees' daily routines. Excessive overtime and inflexible schedules can make regular physical activity difficult, even for highly motivated people. Businesses can address these barriers by providing reasonable breaks, safe equipment and predictable working hours. Optional exercise classes or support for active commuting may offer additional benefits, provided participation remains voluntary. Such measures could reduce avoidable absence and improve staff retention, although they should not replace adequate staffing or fair workloads. If companies merely promoted gym membership while expecting constant overtime, their health policies would have little practical value.

In conclusion, individuals should make informed decisions about their own health, but employers cannot ignore the effects of workplace conditions. A balanced approach would protect personal freedom while requiring businesses to provide a safe environment and realistic opportunities for healthy routines."""),
]

VOCABULARY = [
    ("a marked increase", "a large and clearly noticeable rise"),
    ("account for", "represent a particular share or explain something"),
    ("by contrast", "used to introduce a difference"),
    ("a widening gap", "a difference that becomes larger"),
    ("remain relatively stable", "change very little over a period"),
    ("means-tested support", "assistance based on a person's financial circumstances"),
    ("opportunity cost", "the benefit lost when another option is chosen"),
    ("social mobility", "movement between social or economic positions"),
    ("allocate resources", "distribute available money, time or materials"),
    ("a balanced approach", "a method that considers competing needs fairly"),
]

TASK1_ANALYSIS = """Structure: Paragraph 1 paraphrases the chart. Paragraph 2 gives the overview without listing every number. Paragraph 3 compares the earlier figures. Paragraph 4 reports later values and changes.

Task Achievement: Cover both years and every age group; identify the highest and lowest groups and the overall direction. This is a practice model aiming at advanced writing, not an officially assessed Band 8.5 script. The figures are synthetic educational data, not research findings.

Vocabulary | Meaning
stood at | had a particular value
respectively | in the same order as the items mentioned
recorded an increase | showed a rise
percentage points | the arithmetic difference between two percentages

Grammar: Use past simple for completed years: 'The figure rose.' Use 'while' to contrast groups and 'from ... to ...' to give endpoints. An increase BY ten is different from an increase TO ten. Use hours for time and percentage points for differences between percentages.

Cohesion: Group related figures, keep the order of age groups consistent, and use 'the oldest group' rather than repeating the full age label every time.

Common mistakes: Do not give reasons that are not in the chart, confuse units, describe a rise as a percentage-point change when the unit is hours, or omit the overview.

Practice: Write a two-sentence overview without numbers. Then compare the youngest and oldest groups in one complex sentence."""

TASK2_ANALYSIS = """Structure: Paragraph 1 introduces the issue and states a position. Paragraph 2 develops the first argument with explanation. Paragraph 3 considers a competing concern and develops a qualified response. Paragraph 4 summarises the position without introducing a new claim.

Task Response: Address every part of the question. The opinion remains consistent, while qualifications make the argument precise. Examples illustrate mechanisms rather than inventing statistics. This is an unofficial advanced practice model, not a guaranteed examination score.

Vocabulary | Meaning
substantial | large or important
sustainable | able to continue over time
a practical alternative | another option that can realistically be used
limited resources | a restricted supply of money, staff or time

Grammar: Notice subordinate clauses introduced by 'although', relative clauses with 'who' or 'which', and conditional patterns. 'If a policy were poorly designed, its benefits would be limited' expresses a hypothetical result. Keep subjects and verbs in agreement.

Cohesion: Each paragraph has one controlling idea. Pronouns and phrases such as 'this approach' link ideas without adding a connector to every sentence. Contrast must reflect a real logical difference.

Common mistakes: Avoid memorised introductions, unsupported absolute claims, one-sentence body paragraphs and a conclusion that contradicts the introduction. Do not replace precise words with unfamiliar synonyms merely to appear sophisticated.

Practice: Write one topic sentence supporting the opposite view. Develop it with a reason and a concrete example, then add a sentence explaining its limitation."""


def word_count(text):
    return len(text.split())


def chart_for(day):
    index = (day - EPOCH).days % 3
    topics = [
        ("Average Weekly Hours Spent on Social Media by Age Group (2015 vs 2024)",
         "average weekly hours spent on social media", "Hours per week", "hours",
         [8, 12, 9, 6, 3], [18, 22, 15, 10, 6]),
        ("Weekly Public Transport Use by Age Group (2015 vs 2024)",
         "the share of people using public transport weekly", "Percentage of people", "%",
         [35, 45, 30, 25, 15], [55, 65, 50, 40, 30]),
        ("Regular Physical Activity by Age Group (2015 vs 2024)",
         "the share of people doing regular physical activity", "Percentage of people", "%",
         [40, 50, 35, 30, 20], [60, 70, 55, 45, 35]),
    ]
    title, measure, ylabel, unit, old, new = topics[index]
    return {"title": title, "measure": measure, "ylabel": ylabel, "unit": unit,
            "groups": ["13–17", "18–24", "25–34", "35–49", "50+"],
            "years": [2015, 2024], "old": old, "new": new}


def fallback_lesson(day):
    chart = chart_for(day)
    a, b = chart["old"], chart["new"]
    suffix = " hours" if chart["unit"] == "hours" else "%"
    delta_unit = "hours" if chart["unit"] == "hours" else "percentage points"
    fmt = lambda n: f"{n}{suffix}"  # noqa: E731
    answer = f"""The bar chart compares {chart['measure']} across five age groups in 2015 and 2024. It presents figures for people aged 13–17, 18–24, 25–34, 35–49 and 50 or above, allowing differences between both age categories and years to be examined.

Overall, every age group recorded an increase over the period. People aged 18–24 had the highest figures in both years, whereas those aged 50 and over consistently recorded the lowest values. The ranking of the five groups remained unchanged.

In 2015, the figure for the 18–24 group stood at {fmt(a[1])}, compared with {fmt(a[2])} among 25–34-year-olds and {fmt(a[0])} among teenagers. The two oldest categories had lower figures, at {fmt(a[3])} and {fmt(a[4])}, respectively.

By 2024, the values for teenagers and young adults had risen to {fmt(b[0])} and {fmt(b[1])}, respectively. The figure for the 25–34 group reached {fmt(b[2])}, while the corresponding values for those aged 35–49 and 50 or above were {fmt(b[3])} and {fmt(b[4])}. The youngest group therefore recorded an increase of {b[0] - a[0]} {delta_unit}, compared with {b[4] - a[4]} in the oldest group."""
    prompt, essay = ESSAYS[(day - EPOCH).days % 3]
    return {"date": day.isoformat(), "source": "Offline curated rotation (3 lessons; repeats every 3 days)",
            "chart": chart, "task1_prompt": f"The chart shows {chart['measure']} by age group in 2015 and 2024. "
            "Summarise the information by selecting and reporting the main features, and make comparisons where relevant.",
            "task1_answer": answer, "task1_analysis": TASK1_ANALYSIS,
            "task2_prompt": prompt, "task2_answer": essay, "task2_analysis": TASK2_ANALYSIS,
            "vocabulary": [{"phrase": p, "meaning": m} for p, m in
                           VOCABULARY[(day - EPOCH).days % 10:] + VOCABULARY[:(day - EPOCH).days % 10]]}


def validate_lesson(lesson, chart):
    if lesson.get("chart") != chart:
        raise ValueError("Chart data must not change")
    for task, low, high in [("task1", 150, 190), ("task2", 250, 290)]:
        for field in ("prompt", "answer", "analysis"):
            value = lesson.get(f"{task}_{field}")
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Missing {task} {field}")
        if not low <= word_count(lesson[f"{task}_answer"]) <= high:
            raise ValueError(f"{task} word count out of range")
        if len(lesson[f"{task}_answer"].split("\n\n")) != 4:
            raise ValueError("Answers must have four paragraphs")
    vocab = lesson.get("vocabulary")
    if not isinstance(vocab, list) or len(vocab) != 10 or any(
        not isinstance(v, dict) or not all(isinstance(v.get(k), str) and v[k].strip()
                                         for k in ("phrase", "meaning")) for v in vocab
    ):
        raise ValueError("Exactly ten vocabulary entries required")
    # Reject non-English daily prose (including Persian); conversation is intentionally bilingual.
    prose = " ".join(lesson[f"{t}_{f}"] for t in ("task1", "task2")
                     for f in ("prompt", "answer", "analysis")) + json.dumps(vocab, ensure_ascii=False)
    if re.search(r"[\u0600-\u06ff]", prose):
        raise ValueError("Daily lesson must be in English")


def get_lesson(day, directory, tutor=None):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"lesson-{day.isoformat()}.json"
    chart = chart_for(day)
    if path.exists():
        try:
            result = json.loads(path.read_text())
            validate_lesson(result, chart)
            return result
        except (ValueError, KeyError, TypeError, AttributeError):
            LOG.warning("Invalid lesson cache; rebuilding")
    result = fallback_lesson(day)
    if tutor:
        prompt = f"""Create a NEW daily Academic IELTS lesson for {day.isoformat()}, entirely in English.
Return a JSON object with keys task2_prompt, task2_answer, task2_analysis, vocabulary.
Vocabulary is exactly 10 objects with phrase and meaning.
Use exactly four paragraphs in the answer, separated by two newlines. Task 2: 250-290
whitespace-separated words. Aim at Band 8.5 quality but never guarantee a score.
Task 1 is rendered separately from verified numerical templates, so do not generate it.
Task 2 should be a fresh IELTS-style question
on education, technology, health, environment or society, varying your topic with the date.
Each analysis must cover paragraph structure, Task Achievement/Response, a vocabulary table,
grammar including complex or conditional forms, cohesion, common mistakes and a practice task.
Do not include markdown code fences. Do not include the chart in your response."""
        try:
            generated = tutor.complete([{"role": "system", "content": "You write accurate English IELTS lessons as JSON."},
                                        {"role": "user", "content": prompt}], json_mode=True)
            if not isinstance(generated, dict):
                raise ValueError("Expected object")
            candidate = copy.deepcopy(result)
            for key in ("task2_prompt", "task2_answer", "task2_analysis", "vocabulary"):
                candidate[key] = generated[key]
            candidate["source"] = "Verified numerical Task 1 template + AI-generated Task 2/vocabulary; unofficial"
            validate_lesson(candidate, chart)
            result = candidate
        except (AIError, ValueError, KeyError, TypeError, AttributeError):
            LOG.warning("AI lesson unavailable or invalid; using labelled curated lesson")
    validate_lesson(result, chart)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return copy.deepcopy(result)


def vocabulary_text(lesson):
    return "Vocabulary — " + lesson["date"] + "\n\n" + "\n".join(
        f"{i}. {v['phrase']} — {v['meaning']}" for i, v in enumerate(lesson["vocabulary"], 1))


def render_lesson(lesson):
    return (f"IELTS Daily Practice — {lesson['date']}\n{lesson['source']}\n"
            "Advanced models aiming at Band 8.5; not an official score.\nSynthetic chart data.\n\n"
            f"TASK 1 — ACADEMIC\n{lesson['task1_prompt']}\n\n"
            f"MODEL ANSWER ({word_count(lesson['task1_answer'])} words)\n{lesson['task1_answer']}\n\n"
            f"ANALYSIS\n{lesson['task1_analysis']}\n\n"
            f"TASK 2 — ACADEMIC\n{lesson['task2_prompt']}\n\n"
            f"MODEL ANSWER ({word_count(lesson['task2_answer'])} words)\n{lesson['task2_answer']}\n\n"
            f"ANALYSIS\n{lesson['task2_analysis']}\n\n{vocabulary_text(lesson)}")
