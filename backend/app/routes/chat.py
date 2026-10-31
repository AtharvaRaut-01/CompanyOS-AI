import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.llm_service import (
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    generate_response,
)


logger = logging.getLogger(__name__)
router = APIRouter()


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    response: str


@router.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    try:
        ai_response = generate_response(request.message)
    except LLMRateLimitError as error:
        logger.warning("Gemini rate limit reached")
        raise HTTPException(
            status_code=429,
            detail="The AI service is rate limited. Please try again later.",
        ) from error
    except LLMConfigurationError as error:
        logger.error("Gemini API key is not configured")
        raise HTTPException(
            status_code=503,
            detail="The AI service is not configured.",
        ) from error
    except LLMProviderError as error:
        logger.error("Gemini provider request failed")
        raise HTTPException(
            status_code=502,
            detail="The AI service is currently unavailable. Please try again later.",
        ) from error

    return ChatResponse(response=ai_response)
