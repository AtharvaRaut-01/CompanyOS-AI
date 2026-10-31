from functools import lru_cache

from google import genai
from google.genai import errors, types

from app.config import get_settings


class LLMProviderError(Exception):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMConfigurationError(Exception):
    pass


@lru_cache
def _get_client() -> genai.Client:
    api_key = get_settings().GEMINI_API_KEY
    if api_key is None or not api_key.get_secret_value().strip():
        raise LLMConfigurationError("Gemini API key is not configured.")

    return genai.Client(api_key=api_key.get_secret_value())


def generate_response(user_message: str) -> str:
    settings = get_settings()

    try:
        response = _get_client().models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=user_message,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are CompanyOS AI, an enterprise assistant. "
                    "Answer clearly, professionally, and accurately. "
                    "If you do not know something, say so. "
                    "Never invent company policies or employee information."
                ),
                temperature=0.3,
                max_output_tokens=1000,
            ),
        )
    except errors.ClientError as error:
        if error.code == 429:
            raise LLMRateLimitError("Gemini rate limit reached.") from None
        raise LLMProviderError("Gemini rejected the request.") from None
    except errors.APIError:
        raise LLMProviderError("Gemini request failed.") from None

    if not response.text or not response.text.strip():
        raise LLMProviderError("Gemini returned an empty response.")

    return response.text
