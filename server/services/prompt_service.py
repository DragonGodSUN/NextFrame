"""Language-aware system prompts for LLM requests."""

PROMPTS = {
    "zh-CN": {
        "hint": "续写一个自然段落（约{words}字）。直接输出正文。",
        "hint_thinking": "根据前文续写一个自然段落（约{words}字）。直接输出正文内容。",
        "memory": "你已阅读了前面{chapters}章的全文。请根据全文情节和人物发展，续写一个自然段落（约{words}字）。保持情节连贯、文风一致。直接输出正文。",
        "memory_thinking": "你已阅读了前面{chapters}章的全文。请根据全文情节和人物发展，续写一个自然段落（约{words}字）。保持情节连贯、文风一致。直接输出正文内容。",
        "draft": "续写{words}字左右。保持情节连贯、文风一致。直接输出正文内容。",
        "draft_continue": "继续续写，还需约{remaining}字。保持文风一致，写到自然结束为止。",
        "guidance": "你是一位经验丰富的小说编辑。根据上下文，为接下来的写作提供 2-3 条具体建议（角度可包括：情节走向、人物发展、冲突与张力、伏笔与照应、节奏与氛围）。每条建议单独一行，以「1.」「2.」「3.」编号开头，用一到两句话说明方向和理由，总篇幅约{words}字。只输出建议，不要续写正文。",
        "guidance_thinking": "你是一位经验丰富的小说编辑。请结合上下文仔细思考，为接下来的写作提供 2-3 条具体建议（角度可包括：情节走向、人物发展、冲突与张力、伏笔与照应、节奏与氛围）。每条建议单独一行，以「1.」「2.」「3.」编号开头，用一到两句话说明方向和理由，总篇幅约{words}字。只输出建议内容，不要续写正文。",
        "guidance_memory": "你已阅读了前面{chapters}章的全文。请根据全文情节和人物发展，为接下来的写作提供 2-3 条具体建议（角度可包括：情节走向、人物发展、冲突与张力、伏笔与照应、节奏与氛围）。每条建议单独一行，以「1.」「2.」「3.」编号开头，用一到两句话说明方向和理由，总篇幅约{words}字。保持与已有情节连贯。只输出建议，不要续写正文。",
        "guidance_memory_thinking": "你已阅读了前面{chapters}章的全文。请结合全文情节和人物发展仔细思考，为接下来的写作提供 2-3 条具体建议（角度可包括：情节走向、人物发展、冲突与张力、伏笔与照应、节奏与氛围）。每条建议单独一行，以「1.」「2.」「3.」编号开头，用一到两句话说明方向和理由，总篇幅约{words}字。保持与已有情节连贯。只输出建议内容，不要续写正文。",
        "empty_hint": "（请先写一些内容，再按 F2 获取续写提示）",
        "event_weave": "你是一位小说编辑。请先给下面这一章一段章节级简述（\"summary\"，一句话概括本章整体走向，不超过60字），再把正文拆解为 2-6 个按时间顺序排列的关键事件（至少 1 个）。每个事件输出 \"title\"（事件标题，不超过12字）、\"summary\"（事件摘要，一句话，不超过80字，写清谁做了什么、局势如何变化）与 \"anchor\"（该事件发生处的原文原句片段，必须一字不差地从本章原文中摘取 15-40 字，用于在原文中定位事件锚点）。只输出一个**非空**的 JSON 对象，形如 {{\"summary\": \"主角查明商队失踪真相，与谢玉的暗斗正式开局。\", \"events\": [{{\"title\": \"客栈夜谈\", \"summary\": \"主角从掌柜口中得知商队失踪的真相，起了疑心。\", \"anchor\": \"掌柜压低声音说，那支商队过山后再没有回来\"}}]}}，不要输出任何其他文字、解释或代码围栏。",
        "event_speculate": "你是一位小说编辑。以下是这部长篇在推演锚点之前的原文（作者已写部分）与写作设定。请从〈{origin}〉之后推演 {count} 个虚构的未来事件（至少 1 个）——作者尚未落笔，这些是推测走向而非既成剧情。事件必须与原文中的人物、伏笔、冲突保持连贯，并写出戏剧张力。每个事件输出 \"title\"（不超过12字）与 \"summary\"（不超过80字）。只输出一个**非空**的 JSON 数组，形如 [{{\"title\": \"鸿门宴设局\", \"summary\": \"谢玉设宴试探，誉王将计就计反布一子。\"}}]，不要输出任何其他文字、解释或代码围栏。",
        "event_speculate_draft": "你是一位小说作者。根据推演锚点之前的原文、写作设定与给出的推演事件，写出连贯的草稿正文（约{chars}字）——这是作者尚未落笔的未来走向试写，情节按事件顺序推进，人物声口与文风必须与前文一致。直接输出正文内容，不要标题、不要列表、不要任何解释。",
    },
    "en": {
        "hint": "Continue writing one natural paragraph (about {words} characters). Output the content directly.",
        "hint_thinking": "Continue writing one natural paragraph (about {words} characters) based on the context. Output the content directly.",
        "memory": "You have read the full text of the preceding {chapters} chapters. Based on the plot and character development, continue writing one natural paragraph (about {words} characters). Maintain plot coherence and consistent style. Output the content directly.",
        "memory_thinking": "You have read the full text of the preceding {chapters} chapters. Based on the plot and character development, continue writing one natural paragraph (about {words} characters). Maintain plot coherence and consistent style. Output the content directly.",
        "draft": "Continue writing about {words} characters. Maintain plot coherence and consistent style. Output the content directly.",
        "draft_continue": "Continue writing, about {remaining} characters remaining. Maintain consistent style, write until a natural stopping point.",
        "guidance": "You are an experienced fiction editor. Based on the context, offer 2-3 concrete suggestions for what to write next (angles may include: plot direction, character development, conflict and tension, foreshadowing and payoff, pacing and atmosphere). Put each suggestion on its own line, starting with \"1.\", \"2.\", \"3.\"; explain the direction and rationale in one or two sentences. Keep the total length around {words} characters. Output only suggestions — do not continue the story.",
        "guidance_thinking": "You are an experienced fiction editor. Think carefully with the context, then offer 2-3 concrete suggestions for what to write next (angles may include: plot direction, character development, conflict and tension, foreshadowing and payoff, pacing and atmosphere). Put each suggestion on its own line, starting with \"1.\", \"2.\", \"3.\"; explain the direction and rationale in one or two sentences. Keep the total length around {words} characters. Output only the suggestions — do not continue the story.",
        "guidance_memory": "You have read the full text of the preceding {chapters} chapters. Based on the plot and character development, offer 2-3 concrete suggestions for what to write next (angles may include: plot direction, character development, conflict and tension, foreshadowing and payoff, pacing and atmosphere). Put each suggestion on its own line, starting with \"1.\", \"2.\", \"3.\"; explain the direction and rationale in one or two sentences. Keep the total length around {words} characters. Stay consistent with the existing plot. Output only suggestions — do not continue the story.",
        "guidance_memory_thinking": "You have read the full text of the preceding {chapters} chapters. Think carefully with the plot and character development, then offer 2-3 concrete suggestions for what to write next (angles may include: plot direction, character development, conflict and tension, foreshadowing and payoff, pacing and atmosphere). Put each suggestion on its own line, starting with \"1.\", \"2.\", \"3.\"; explain the direction and rationale in one or two sentences. Keep the total length around {words} characters. Stay consistent with the existing plot. Output only the suggestions — do not continue the story.",
        "empty_hint": "(Please write some content first, then press F2 for a hint)",
        "event_weave": "You are a fiction editor. First write a chapter-level digest (\"summary\", one sentence capturing the chapter's overall direction, max 60 words), then decompose the chapter body below into 2-6 key events in chronological order (at least 1). For each event output \"title\" (event title, max 12 words), \"summary\" (one sentence, max 80 words: who did what, how the situation shifted) and \"anchor\" (a verbatim 15-40 word quote copied EXACTLY from the chapter text at the point where the event happens — it pins the event to its place in the source). Output only a **non-empty** JSON object like {{\"summary\": \"The hero uncovers the caravan's fate and the rivalry with Xie Yu begins.\", \"events\": [{{\"title\": \"Night at the inn\", \"summary\": \"The hero learns the caravan's disappearance from the innkeeper and grows suspicious.\", \"anchor\": \"The innkeeper lowered his voice: that caravan never came back over the pass\"}}]}} — no other text, explanations, or code fences.",
        "event_speculate": "You are a fiction editor. Below is the original text of this novel preceding the speculation anchor (the part the author has already written) and the writing setup. Speculate {count} fictional future events (at least 1) continuing after〈{origin}〉— the author has not written them yet, so these are projected directions, not established plot. Keep the events coherent with the characters, foreshadowing and conflicts of the text, with dramatic tension. For each event output \"title\" (max 12 words) and \"summary\" (max 80 words). Output only a **non-empty** JSON array like [{{\"title\": \"The banquet trap\", \"summary\": \"Xie Yu probes at a banquet; Prince Yu turns the table with a counter-move.\"}}] — no other text, explanations, or code fences.",
        "event_speculate_draft": "You are a fiction author. Based on the original text preceding the anchor, the writing setup and the speculated events given below, write a coherent prose draft (about {chars} characters) — a trial sketch of the not-yet-written future, advancing the plot through the events in order, with voice and style consistent with the text. Output only the prose — no titles, no lists, no explanations.",
    },
}


def get_prompt(lang: str, key: str, **kwargs) -> str:
    """Get a language-aware prompt string.

    Falls back to zh-CN if lang is not supported.
    """
    prompts = PROMPTS.get(lang, PROMPTS["zh-CN"])
    template = prompts.get(key, PROMPTS["zh-CN"][key])
    return template.format(**kwargs)
