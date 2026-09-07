import logging
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import httpx

from app.api.workflows import active_workflows
from app.schemas.experiment import ModelExperiment

logger = logging.getLogger("labrynn.api.models")

router = APIRouter(prefix="/models", tags=["Models"])


class FetchModelsRequest(BaseModel):
    platform: str
    apiKey: Optional[str] = ""
    endpoint: Optional[str] = None


class LiveModelInfo(BaseModel):
    id: str
    name: str
    contextWindow: Optional[str] = "128k tokens"
    speed: Optional[str] = "Balanced"
    badge: Optional[str] = None
    description: Optional[str] = ""
    isChat: Optional[bool] = True
    ownedBy: Optional[str] = None


class FetchModelsResponse(BaseModel):
    ok: bool
    platform: str
    models: list[LiveModelInfo]
    count: int
    fetchedAt: str
    message: Optional[str] = None


@router.get("/{project_id}", response_model=list[ModelExperiment])
async def get_models(project_id: str):
    """Returns the resource-aware model tournament results for a given project."""
    workflow = active_workflows.get(project_id)
    if not workflow:
        return []
    return workflow.get("models", [])


@router.post("/fetch-live", response_model=FetchModelsResponse)
async def fetch_live_models(payload: FetchModelsRequest):
    """
    Live model discovery: queries the provider's remote API in real time using the user's
    provided API credentials to return currently active and available models.
    """
    platform = payload.platform.lower().strip()
    api_key = (payload.apiKey or "").strip()
    endpoint = payload.endpoint

    if not platform:
        raise HTTPException(status_code=400, detail="Platform identifier is required.")

    if platform != "ollama" and not api_key:
        raise HTTPException(
            status_code=400,
            detail=f"Please enter an API key for {payload.platform} to fetch live models.",
        )

    import datetime
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    models: list[LiveModelInfo] = []

    async with httpx.AsyncClient(timeout=12.0) as client:
        try:
            if platform == "openai":
                resp = await client.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code != 200:
                    err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    err_msg = err_json.get("error", {}).get("message") or f"OpenAI error: HTTP {resp.status_code}"
                    raise HTTPException(status_code=resp.status_code, detail=err_msg)

                data = resp.json().get("data", [])
                non_chat = ("text-embedding", "dall-e", "whisper", "tts", "babbage", "davinci")

                for item in data:
                    mid = item.get("id", "")
                    is_specialized = any(mid.startswith(prefix) for prefix in non_chat)
                    is_chat = not is_specialized and any(k in mid for k in ("gpt", "o1", "o3", "chat"))

                    context = "128k tokens"
                    speed = "Balanced"
                    badge = None
                    desc = f"OpenAI live model: {mid}."

                    if mid.startswith("o3"):
                        context = "200k tokens"
                        speed = "Deep Reasoning"
                        badge = "STEM & Logic Champion"
                        desc = "Frontier reasoning model specialized in empirical verification, math, and code."
                    elif mid.startswith("o1"):
                        context = "200k tokens"
                        speed = "Deep Reasoning"
                        badge = "Deep Reasoning Flagship"
                        desc = "Slow-thinking model utilizing extensive chain-of-thought hypothesis verification."
                    elif "gpt-4o-mini" in mid:
                        context = "128k tokens"
                        speed = "Ultra Fast"
                        badge = "Cost & Speed Optimized"
                        desc = "Fast, lightweight model for high-frequency exploratory queries."
                    elif "gpt-4o" in mid:
                        context = "128k tokens"
                        speed = "Fast"
                        badge = "Multimodal Flagship"
                        desc = "Versatile multimodal flagship model with robust general data analysis."
                    elif "gpt-4.5" in mid:
                        context = "128k tokens"
                        speed = "Balanced"
                        badge = "Latest Frontier"
                        desc = "Frontier reasoning engine with high instruction following nuance."
                    elif "gpt-4" in mid:
                        context = "128k tokens"
                        speed = "Balanced"
                        desc = "Standard GPT-4 model with verified reliability on complex tasks."

                    models.append(
                        LiveModelInfo(
                            id=mid,
                            name=mid,
                            contextWindow=context,
                            speed=speed,
                            badge=badge,
                            description=desc,
                            isChat=is_chat,
                            ownedBy=item.get("owned_by"),
                        )
                    )

                # Sort models: modern reasoning & chat first
                def sort_key(m: LiveModelInfo):
                    if m.id.startswith("o3"):
                        return 100
                    if m.id.startswith("o1"):
                        return 90
                    if m.id.startswith("gpt-4.5"):
                        return 80
                    if m.id.startswith("gpt-4o"):
                        return 70
                    if "gpt-4" in m.id:
                        return 60
                    if m.isChat:
                        return 50
                    return 10

                models.sort(key=sort_key, reverse=True)

            elif platform == "anthropic":
                resp = await client.get(
                    "https://api.anthropic.com/v1/models?limit=50",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                    },
                )
                if resp.status_code != 200:
                    err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    err_msg = err_json.get("error", {}).get("message") or f"Anthropic error: HTTP {resp.status_code}"
                    raise HTTPException(status_code=resp.status_code, detail=err_msg)

                data = resp.json().get("data", [])
                for item in data:
                    mid = item.get("id", "")
                    disp_name = item.get("display_name") or mid
                    speed = "Balanced"
                    badge = None
                    desc = f"Anthropic foundation model: {disp_name}."

                    if "3-7-sonnet" in mid:
                        speed = "Deep Reasoning"
                        badge = "Hybrid Reasoning Flagship"
                        desc = "Hybrid reasoning and code synthesis model. Excels at complex data pipelines."
                    elif "3-5-sonnet" in mid:
                        speed = "Balanced"
                        badge = "Technical Flagship"
                        desc = "High-performance frontier model for rigorous data analysis and schema verification."
                    elif "3-5-haiku" in mid:
                        speed = "Ultra Fast"
                        badge = "Sub-Second Latency"
                        desc = "Low-latency preprocessing and rapid hypothesis screening."
                    elif "opus" in mid:
                        speed = "Deep Reasoning"
                        badge = "Deep Analysis"
                        desc = "In-depth theoretical research model."

                    models.append(
                        LiveModelInfo(
                            id=mid,
                            name=disp_name,
                            contextWindow="200k tokens",
                            speed=speed,
                            badge=badge,
                            description=desc,
                            isChat=True,
                        )
                    )

                def anthropic_sort(m: LiveModelInfo):
                    if "3-7-sonnet" in m.id:
                        return 10
                    if "3-5-sonnet" in m.id:
                        return 9
                    if "3-5-haiku" in m.id:
                        return 8
                    if "opus" in m.id:
                        return 7
                    return 1

                models.sort(key=anthropic_sort, reverse=True)

            elif platform == "google":
                resp = await client.get(
                    f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
                )
                if resp.status_code != 200:
                    err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    err_msg = err_json.get("error", {}).get("message") or f"Google Gemini error: HTTP {resp.status_code}"
                    raise HTTPException(status_code=resp.status_code, detail=err_msg)

                data = resp.json().get("models", [])
                for item in data:
                    methods = item.get("supportedGenerationMethods", [])
                    if methods and "generateContent" not in methods:
                        continue

                    raw_name = item.get("name", "")
                    clean_id = raw_name.replace("models/", "")
                    disp_name = item.get("displayName") or clean_id
                    tokens = item.get("inputTokenLimit") or 1000000

                    ctx = f"{tokens // 1000000}M tokens" if tokens >= 1000000 else f"{tokens // 1000}k tokens"
                    speed = "Ultra Fast" if "flash" in clean_id else "Deep Reasoning"
                    badge = f"{ctx} Context"

                    if "2.5" in clean_id or "2.0" in clean_id:
                        badge += " • Latest"

                    models.append(
                        LiveModelInfo(
                            id=clean_id,
                            name=disp_name,
                            contextWindow=ctx,
                            speed=speed,
                            badge=badge,
                            description=item.get("description") or f"Google Gemini model ({clean_id}).",
                            isChat=True,
                        )
                    )

                def google_sort(m: LiveModelInfo):
                    if "2.5-flash" in m.id:
                        return 10
                    if "2.0-flash" in m.id:
                        return 9
                    if "2.0-pro" in m.id:
                        return 8
                    if "1.5-pro" in m.id:
                        return 7
                    if "1.5-flash" in m.id:
                        return 6
                    return 1

                models.sort(key=google_sort, reverse=True)

            elif platform == "deepseek":
                resp = await client.get(
                    "https://api.deepseek.com/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code != 200:
                    err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    err_msg = err_json.get("error", {}).get("message") or f"DeepSeek error: HTTP {resp.status_code}"
                    raise HTTPException(status_code=resp.status_code, detail=err_msg)

                data = resp.json().get("data", [])
                for item in data:
                    mid = item.get("id", "")
                    is_reasoner = "reasoner" in mid or "r1" in mid
                    name = "DeepSeek-R1 (Reasoner)" if is_reasoner else "DeepSeek-V3" if mid == "deepseek-chat" else mid

                    models.append(
                        LiveModelInfo(
                            id=mid,
                            name=name,
                            contextWindow="64k tokens",
                            speed="Deep Reasoning" if is_reasoner else "Fast",
                            badge="Chain-of-Thought Flagship" if is_reasoner else "High Throughput",
                            description="Reinforced reasoning with chain-of-thought." if is_reasoner else "General reasoning and coding model.",
                            isChat=True,
                            ownedBy=item.get("owned_by"),
                        )
                    )

            elif platform == "groq":
                resp = await client.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code != 200:
                    err_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
                    err_msg = err_json.get("error", {}).get("message") or f"Groq error: HTTP {resp.status_code}"
                    raise HTTPException(status_code=resp.status_code, detail=err_msg)

                data = resp.json().get("data", [])
                active_list = [m for m in data if m.get("active") is not False]
                for item in active_list:
                    mid = item.get("id", "")
                    ctx_num = item.get("context_window") or 128000
                    ctx_str = f"{round(ctx_num / 1000)}k tokens"
                    badge = "300+ tok/sec LPU"
                    speed = "Ultra Fast"

                    if "r1" in mid or "reasoner" in mid:
                        speed = "Fast"
                        badge = "Distilled Reasoning"
                    elif "llama-3.3" in mid:
                        badge = "Flagship Versatile"

                    models.append(
                        LiveModelInfo(
                            id=mid,
                            name=mid,
                            contextWindow=ctx_str,
                            speed=speed,
                            badge=badge,
                            description=f"Groq hardware-accelerated model {mid} running on LPUs.",
                            isChat=True,
                            ownedBy=item.get("owned_by"),
                        )
                    )

            elif platform == "ollama":
                target_host = (endpoint or api_key or "http://localhost:11434").rstrip("/")
                try:
                    resp = await client.get(f"{target_host}/api/tags", timeout=5.0)
                except Exception as ex:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Could not reach Ollama at {target_host}. Ensure Ollama is running ('ollama serve'). Error: {ex}",
                    )

                if resp.status_code != 200:
                    raise HTTPException(status_code=resp.status_code, detail=f"Ollama returned HTTP {resp.status_code}")

                data = resp.json().get("models", [])
                if not data:
                    return FetchModelsResponse(
                        ok=True,
                        platform="ollama",
                        models=[],
                        count=0,
                        fetchedAt=now_iso,
                        message="Ollama is connected, but no local models were found. Run 'ollama pull qwen2.5-coder' in terminal.",
                    )

                for item in data:
                    mid = item.get("name") or item.get("model") or "unknown"
                    details = item.get("details", {})
                    param_size = details.get("parameter_size", "")
                    family = details.get("family", "")
                    quant = details.get("quantization_level", "")
                    size_bytes = item.get("size", 0)
                    size_gb = f"{size_bytes / (1024 ** 3):.1f} GB" if size_bytes else ""

                    models.append(
                        LiveModelInfo(
                            id=mid,
                            name=mid,
                            contextWindow="Configurable Context",
                            speed="Balanced",
                            badge=f"{param_size} Local" if param_size else "Air-Gapped",
                            description=f"Local on-premises model ({' • '.join(filter(None, [family, param_size, quant, size_gb]))}).",
                            isChat=True,
                        )
                    )

            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Platform '{platform}' is not supported for live model retrieval.",
                )

        except HTTPException:
            raise
        except httpx.TimeoutException:
            raise HTTPException(
                status_code=504,
                detail=f"Timeout connecting to {platform} API. Check your internet connection and proxy settings.",
            )
        except Exception as ex:
            logger.error("Error fetching live models for %s: %s", platform, ex, exc_info=True)
            raise HTTPException(status_code=500, detail=str(ex))

    return FetchModelsResponse(
        ok=True,
        platform=platform,
        models=models,
        count=len(models),
        fetchedAt=now_iso,
    )
