import json
import logging
from typing import Any, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.config import settings

logger = logging.getLogger("labrynn.llm_factory")


class MockLabrynnChatModel(BaseChatModel):
    """Deterministic, high-fidelity mock LLM for offline harness execution and testing."""

    model_name: str = "mock-labrynn-reasoner"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        last_msg = messages[-1].content if messages else ""
        text_content = str(last_msg)

        # Generate intelligent contextual mock responses based on prompt keywords
        if "HYPOTHESIS" in text_content.upper() or "HYPOTHESES" in text_content.upper():
            response = (
                "HYPOTHESIS_FORMULATION:\n"
                "1. Primary Variance Driver: High churn is concentrated in accounts with unresolved support tickets.\n"
                "2. Secondary Cohort Drift: The Small-Medium Business (SMB) tier exhibits a 2.4x steeper churn slope compared to Enterprise.\n"
                "3. Usage Decay Warning: Login frequency dropped >40% in the 30 days prior to contract cancellation."
            )
        elif "CODE" in text_content.upper() or "EXECUTE" in text_content.upper():
            response = (
                "```python\n"
                "import pandas as pd\n"
                "import numpy as np\n\n"
                "# Segment analysis on target churn\n"
                "df = pd.read_csv(DATASET_PATH)\n"
                "summary = df.groupby('segment')['churn'].mean().reset_index()\n"
                "print(summary.to_string(index=False))\n"
                "```"
            )
        elif "FINDING" in text_content.upper() or "EVALUATE" in text_content.upper():
            response = (
                "FINDING_RECORD:\n"
                "Title: Support Ticket Resolution Latency Strongly Correlates with Churn\n"
                "Impact: +31.4% churn probability for tickets open > 72 hours\n"
                "Confidence: 0.94\n"
                "ColumnRef: support_tickets_pending"
            )
        else:
            response = (
                "Labrynn Harness Agent: Analyzed constraints and dataset structure. "
                "Synthesizing next optimal empirical investigation."
            )

        generation = ChatGeneration(message=AIMessage(content=response))
        return ChatResult(generations=[generation])

    @property
    def _llm_type(self) -> str:
        return "mock-labrynn-chat-model"


# Backward compatibility alias
MockLabrynChatModel = MockLabrynnChatModel


def get_llm(model_name: Optional[str] = None, temperature: float = 0.2) -> BaseChatModel:
    """Factory to instantiate the appropriate ChatModel according to configuration."""
    model = model_name or settings.DEFAULT_MODEL

    # Check for OpenAI
    if settings.OPENAI_API_KEY and "gpt" in model.lower():
        try:
            from langchain_openai import ChatOpenAI
            logger.info("Instantiating ChatOpenAI with model %s", model)
            return ChatOpenAI(
                model=model,
                api_key=settings.OPENAI_API_KEY,
                temperature=temperature,
            )
        except Exception as e:
            logger.warning("Failed to initialize ChatOpenAI: %s. Falling back.", e)

    # Check for Anthropic
    if settings.ANTHROPIC_API_KEY and "claude" in model.lower():
        try:
            from langchain_anthropic import ChatAnthropic
            logger.info("Instantiating ChatAnthropic with model %s", model)
            return ChatAnthropic(
                model=model,
                api_key=settings.ANTHROPIC_API_KEY,
                temperature=temperature,
            )
        except Exception as e:
            logger.warning("Failed to initialize ChatAnthropic: %s. Falling back.", e)

    # High-fidelity mock fallback
    logger.info("Using MockLabrynnChatModel for model-agnostic harness execution.")
    return MockLabrynnChatModel()
