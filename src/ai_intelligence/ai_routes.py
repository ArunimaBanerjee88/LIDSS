from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.ai_intelligence.ollama_service import ask_local_llm

router = APIRouter(
    prefix="/api/ai",
    tags=["AI Intelligence"]
)

@router.get("/health")
def ai_health():
    return {
        "status": "AI module registered",
        "model": "qwen2.5:3b",
        "runtime": "Ollama Local"
    }

class AIRequest(BaseModel):
    prompt: str


@router.post("/ask")
def ask_ai(request: AIRequest):

    try:
        result = ask_local_llm(request.prompt)

        return {
            "success": True,
            "model": "qwen2.5:3b",
            "response": result
        }

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=f"Local LLM error: {str(e)}"
        )