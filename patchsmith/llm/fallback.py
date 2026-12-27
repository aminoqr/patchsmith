"""Switch to another model when the current one cannot answer.

Free tiers run out. Groq allows 100 requests a day per model, and an agent that
stops there loses the task although other keys would still work. This client
holds several real clients in order of preference and looks like a single one,
so the agent loop does not know that switching exists.
"""
import time
from typing import Callable, List, Optional, Sequence

from patchsmith.llm.base import ChatMessage, LLMError, LLMResponse
from patchsmith.llm.openai_compat import OpenAICompatibleClient

#: A model may keep us waiting this long (a per-minute limit, a retry) before
#: the next one gets its turn.
PATIENCE_SECONDS = 30.0


class FallbackClient:
    """An `LLMClient` that tries several, and stays with the one that works."""

    def __init__(
        self,
        clients: Sequence[OpenAICompatibleClient],
        *,
        patience: float = PATIENCE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        on_switch: Optional[Callable[[str], None]] = None,
    ):
        if not clients:
            raise ValueError("FallbackClient needs at least one client")
        self.clients: List[OpenAICompatibleClient] = list(clients)
        self.patience = patience
        self._clock = clock
        self._on_switch = on_switch

    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        stop: Optional[Sequence[str]] = None,
        max_tokens: Optional[int] = None,
        deadline: Optional[float] = None,
    ) -> LLMResponse:
        """Ask the current model, then the others in order.

        In the first round nobody may wait longer than `patience`. If that gives
        no answer, the second round waits until the real deadline if need be,
        for whichever model is back soonest.
        """
        sent_before = self._requests_sent()
        problems: List[str] = []
        for patient in (False, True):
            if len(self.clients) == 1 and not patient:
                continue
            order = sorted(self.clients, key=lambda c: c.keys.ready_in()) if patient else self.clients
            for client in list(order):
                limit = deadline
                if not patient:
                    soon = self._clock() + self.patience
                    limit = soon if deadline is None else min(deadline, soon)
                try:
                    response = client.complete(
                        messages, stop=stop, max_tokens=max_tokens, deadline=limit
                    )
                except LLMError as exc:
                    problems.append(f"{client.model}: {exc}")
                    continue
                self._stay_with(client, problems)
                # Requests to the models that failed were made as well.
                response.requests = self._requests_sent() - sent_before
                response.retries = response.requests - 1
                return response
        raise LLMError("; ".join(problems[-len(self.clients):]))

    def _stay_with(self, client: OpenAICompatibleClient, problems: List[str]) -> None:
        """Put the model that answered first, so the next step starts with it."""
        previous = self.clients[0]
        if client is previous:
            return
        self.clients.remove(client)
        self.clients.insert(0, client)
        if self._on_switch is not None:
            reason = problems[0].partition(": ")[2]
            self._on_switch(f"switched from {previous.model} to {client.model} ({reason})")

    def _requests_sent(self) -> int:
        return sum(client.requests_sent for client in self.clients)

    def close(self) -> None:
        for client in self.clients:
            client.close()
