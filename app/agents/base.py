"""
Base Agent — shared infrastructure for all Eeva specialized agents.

Every specialized agent (Branding, Content, Distribution, Lead, Optimization)
inherits from BaseAgent and implements its own LangGraph StateGraph.
"""

import logging
from abc import ABC, abstractmethod
from typing import Any, Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph

from app.config import settings

logger = logging.getLogger(__name__)


class BaseAgent(ABC):
    """Base class for all Eeva specialized agents.

    Each agent gets:
    - A shared Gemini LLM instance
    - A compiled LangGraph workflow
    - A standard `run()` interface
    """

    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
        self.llm = self._init_llm()
        self.graph = self._build_graph()
        logger.info(f"Initialized {self.name} agent")

    def _init_llm(self) -> ChatGoogleGenerativeAI:
        """Initialize the Gemini LLM shared across all agents."""
        return ChatGoogleGenerativeAI(
            model=settings.gemini_vision_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.7,
            max_output_tokens=8192,
        )

    @abstractmethod
    def _build_graph(self):
        """Build the agent's LangGraph workflow. Returns a compiled graph."""
        ...

    async def run(
        self,
        query: str,
        phone_number: str,
        context: Optional[dict[str, Any]] = None,
    ) -> str:
        """Execute the agent and return a text response.

        Args:
            query: The user's request / instruction for this agent.
            phone_number: The user's phone number (for DB lookups).
            context: Optional extra context (business profile, images, etc.).

        Returns:
            A text response string to send back to the user.
        """
        initial_state = self._create_initial_state(query, phone_number, context or {})

        try:
            final_state = await self.graph.ainvoke(initial_state)
            return self._extract_response(final_state)
        except Exception as e:
            logger.error(f"{self.name} agent failed: {e}", exc_info=True)
            return f"I ran into an issue with {self.name.lower()} processing. Please try again."

    @abstractmethod
    def _create_initial_state(
        self, query: str, phone_number: str, context: dict[str, Any]
    ) -> dict:
        """Create the initial state for the graph invocation."""
        ...

    @abstractmethod
    def _extract_response(self, final_state: dict) -> str:
        """Extract the user-facing text response from the final graph state."""
        ...


# ─── Shared Utilities ────────────────────────────────────────────────────────


async def get_business_for_phone(phone_number: str):
    """Get the business record for a phone number. Shared across agents."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models.database import async_session, Business, User

    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return None

        result = await session.execute(
            select(Business)
            .where(Business.owner_id == user.id)
            .options(selectinload(Business.products))
        )
        return result.scalar_one_or_none()


async def get_brand_assets(business_id: int) -> dict:
    """Fetch saved brand assets for a business. Used by Content and Distribution agents."""
    from sqlalchemy import select
    from app.models.database import async_session, BrandAsset

    async with async_session() as session:
        result = await session.execute(
            select(BrandAsset).where(BrandAsset.business_id == business_id)
        )
        assets = result.scalars().all()

    brand = {}
    for asset in assets:
        brand[asset.asset_type] = asset.content
    return brand
