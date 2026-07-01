"""LLM connectivity test endpoint."""

import httpx
from fastapi import APIRouter, HTTPException

from services.config_service import load_config

router = APIRouter(prefix="/api/llm", tags=["llm"])


@router.post("/test")
async def test_llm():
    """Send a minimal prompt to verify LLM connectivity."""
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=400, detail="API Key 未配置")

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5)) as client:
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
                "message": f"连接成功，模型 {cfg.llm_model} 正常响应",
            }
        else:
            body = resp.text[:300]
            return {
                "status": "error",
                "http_code": resp.status_code,
                "message": f"API 返回 HTTP {resp.status_code}: {body}",
            }
    except httpx.TimeoutException:
        return {"status": "error", "message": "连接超时，请检查 API 地址是否正确"}
    except Exception as e:
        return {"status": "error", "message": str(e)[:300]}
