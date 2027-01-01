"""In-memory conversation history storage."""

import logging
from collections import defaultdict
from typing import Dict, List
from uuid import UUID

logger = logging.getLogger(__name__)


class ConversationStore:
    """In-memory store for conversation history keyed by conversation_id."""

    def __init__(self, max_history: int = 20):
        self.max_history = max_history
        self.conversations: Dict[UUID, List[Dict[str, str]]] = defaultdict(list)

    def add_message(self, conversation_id: UUID, role: str, content: str) -> None:
        """Add a message to conversation history."""
        self.conversations[conversation_id].append({"role": role, "content": content})

        # Keep only the most recent messages
        if len(self.conversations[conversation_id]) > self.max_history:
            self.conversations[conversation_id] = self.conversations[conversation_id][
                -self.max_history :
            ]

        logger.debug(
            f"Added {role} message to conversation {conversation_id}. "
            f"History length: {len(self.conversations[conversation_id])}"
        )

    def get_history(self, conversation_id: UUID) -> List[Dict[str, str]]:
        """Retrieve conversation history."""
        return self.conversations[conversation_id].copy()

    def clear_conversation(self, conversation_id: UUID) -> None:
        """Clear conversation history for a specific conversation."""
        if conversation_id in self.conversations:
            del self.conversations[conversation_id]
            logger.info(f"Cleared conversation {conversation_id}")


# Global conversation store instance
conversation_store = ConversationStore()
