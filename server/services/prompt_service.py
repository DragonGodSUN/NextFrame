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
    },
}


def get_prompt(lang: str, key: str, **kwargs) -> str:
    """Get a language-aware prompt string.

    Falls back to zh-CN if lang is not supported.
    """
    prompts = PROMPTS.get(lang, PROMPTS["zh-CN"])
    template = prompts.get(key, PROMPTS["zh-CN"][key])
    return template.format(**kwargs)
