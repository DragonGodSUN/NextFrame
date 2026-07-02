"""Language-aware system prompts for LLM requests."""

PROMPTS = {
    "zh-CN": {
        "hint": "续写一个自然段落（约{words}字）。直接输出正文。",
        "hint_thinking": "根据前文续写一个自然段落（约{words}字）。直接输出正文内容。",
        "memory": "你已阅读了前面{chapters}章的全文。请根据全文情节和人物发展，续写一个自然段落（约{words}字）。保持情节连贯、文风一致。直接输出正文。",
        "memory_thinking": "你已阅读了前面{chapters}章的全文。请根据全文情节和人物发展，续写一个自然段落（约{words}字）。保持情节连贯、文风一致。直接输出正文内容。",
        "draft": "续写{words}字左右。保持情节连贯、文风一致。直接输出正文内容。",
        "draft_continue": "继续续写，还需约{remaining}字。保持文风一致，写到自然结束为止。",
        "empty_hint": "（请先写一些内容，再按 F2 获取续写提示）",
    },
    "en": {
        "hint": "Continue writing one natural paragraph (about {words} characters). Output the content directly.",
        "hint_thinking": "Continue writing one natural paragraph (about {words} characters) based on the context. Output the content directly.",
        "memory": "You have read the full text of the preceding {chapters} chapters. Based on the plot and character development, continue writing one natural paragraph (about {words} characters). Maintain plot coherence and consistent style. Output the content directly.",
        "memory_thinking": "You have read the full text of the preceding {chapters} chapters. Based on the plot and character development, continue writing one natural paragraph (about {words} characters). Maintain plot coherence and consistent style. Output the content directly.",
        "draft": "Continue writing about {words} characters. Maintain plot coherence and consistent style. Output the content directly.",
        "draft_continue": "Continue writing, about {remaining} characters remaining. Maintain consistent style, write until a natural stopping point.",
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
