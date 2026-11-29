"""LLM connectivity test router."""

import httpx
from fastapi import APIRouter, HTTPException, Query

from services.config_service import load_config
from services.ssl_context import build_ssl_context

router = APIRouter(prefix="/api/llm", tags=["llm"])

# Bilingual test messages
_TEST_MSGS = {
    "zh-CN": {
        "no_key": "API Key 未配置",
        "success": "连接成功，模型 {model} 正常响应",
        "http_error": "API 返回 HTTP {code}: {body}",
        "timeout": "连接超时，请检查 API 地址是否正确",
    },
    "en": {
        "no_key": "API Key not configured",
        "success": "Connected successfully, model {model} responding normally",
        "http_error": "API returned HTTP {code}: {body}",
        "timeout": "Connection timed out, please check the API address",
    },
}


@router.post("/test")
async def test_llm(lang: str = Query("zh-CN")):
    """Send a minimal prompt to verify LLM connectivity."""
    msgs = _TEST_MSGS.get(lang, _TEST_MSGS["zh-CN"])
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=400, detail=msgs["no_key"])

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10, connect=5), verify=build_ssl_context()
        ) as client:
            resp = await client.post(
                cfg.llm_api_url,
                headers={
                    "Authorization": f"Bearer {cfg.llm_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": cfg.llm_model,
                    "messages": [
                        {"role": "user", "content": "回复一个字：好"},
                    ],
                    "max_tokens": 2,
                    "temperature": 0,
                },
            )
        if resp.status_code == 200:
            data = resp.json()
            reply = data["choices"][0]["message"]["content"].strip()
            return {
                "status": "ok",
                "model": cfg.llm_model,
                "reply": reply,
                "message": msgs["success"].format(model=cfg.llm_model),
            }
        else:
            body = resp.text[:300]
            return {
                "status": "error",
                "http_code": resp.status_code,
                "message": msgs["http_error"].format(code=resp.status_code, body=body),
            }
    except httpx.TimeoutException:
        return {"status": "error", "message": msgs["timeout"]}
    except Exception as e:
        return {"status": "error", "message": str(e)[:300]}
