"""Calls to Claude, and what each one cost."""
from dataclasses import dataclass

import anthropic
from langsmith import get_current_run_tree, traceable
from pydantic import BaseModel, ValidationError

# Dollars per million tokens: input, output, cache write, cache read.
# https://platform.claude.com/docs/en/about-claude/pricing, checked Dec 24, 2026
PRICES = {
    "claude-opus-5-6": (4.00, 20.00, 5.00, 0.20),
    "claude-sonnet-5-6": (2.00, 10.00, 2.50, 0.10),
}
UNKNOWN_MODEL = (5.00, 25.00, 6.25, 0.50)  # a backup model answered: count it high
SEARCH_PRICE = 0.01

MODELS = {
    "find": "claude-sonnet-5-6",      # cheaper model for reading the web
    "research": "claude-sonnet-5-6",
    "score": "claude-opus-5-6",       # stronger model for judgment and writing
    "draft": "claude-opus-5-6",
}


def web_tools(uses):
    return [{"type": "web_search_20260318", "name": "web_search", "max_uses": uses},
            {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": uses, "max_content_tokens": 6000}]


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
    searches: int = 0
    cost: float = 0.0

    def add(self, response):
        u = response.usage
        written, read = u.cache_creation_input_tokens or 0, u.cache_read_input_tokens or 0
        searches = u.server_tool_use.web_search_requests if u.server_tool_use else 0
        p = PRICES.get(response.model, UNKNOWN_MODEL)
        self.tokens_in += u.input_tokens + written + read
        self.tokens_out += u.output_tokens
        self.searches += searches
        self.cost += (u.input_tokens * p[0] + u.output_tokens * p[1]
                      + written * p[2] + read * p[3]) / 1e6 + searches * SEARCH_PRICE


class SetupError(Exception):
    """Stops the whole run: the sign-in or a model name is wrong."""


class BadAnswer(Exception):
    """Claude replied, but not with something usable. Worth one retry."""


class Claude:
    def __init__(self, api_key=None):
        self.client = anthropic.Anthropic(api_key=api_key)

    def check(self):
        """Free call that catches a missing key or bad model name before any work starts."""
        for model in sorted(set(MODELS.values())):
            try:
                self.client.models.retrieve(model)
            except anthropic.NotFoundError:
                raise SetupError(f"Claude has no model called {model}. Check MODELS in llm.py.")
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, TypeError):
                raise SetupError(f"The Claude API didn't accept your key. Check it and try again.")
            except anthropic.APIConnectionError:
                raise SetupError("Couldn't reach the Claude API. Check your internet connection.")

    def ask(self, *, agent, system, prompt, shape: type[BaseModel], usage: Usage, web=0):
        """Return (answer as a dict, text of everything the web tools returned). web = most searches allowed."""
        return self._ask(agent, MODELS[agent], system, prompt, shape, usage, web)

    @traceable(run_type="llm", name="claude", process_inputs=lambda i: {
        k: i[k] for k in ("agent", "model", "system", "prompt")})
    def _ask(self, agent, model, system, prompt, shape, usage, web):
        messages = [{"role": "user", "content": prompt}]
        request = dict(
            model=model, max_tokens=16000, system=system,
            output_config={"effort": "medium", "format": {
                "type": "json_schema", "schema": anthropic.transform_schema(shape)}},
            cache_control={"type": "ephemeral"},
            # If Claude's safety filter declines by mistake, a backup model answers instead.
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        if web:
            request["tools"] = web_tools(web)
        seen, before = [], (usage.tokens_in, usage.tokens_out, usage.cost)
        for _ in range(4):  # long web research can pause; send it back to continue
            response = self.client.beta.messages.create(messages=messages, **request)
            usage.add(response)
            seen += [b.to_json() for b in response.content if b.type.endswith("tool_result")]
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})
            if response.container:
                request["container"] = response.container.id
        if trace := get_current_run_tree():  # only when LangSmith is on
            sent, wrote = usage.tokens_in - before[0], usage.tokens_out - before[1]
            trace.metadata.update(ls_provider="anthropic", ls_model_name=response.model, usage_metadata={
                "input_tokens": sent, "output_tokens": wrote, "total_tokens": sent + wrote,
                "total_cost": usage.cost - before[2]})
        if response.stop_reason != "end_turn":
            raise BadAnswer(f"Claude stopped early: {response.stop_reason}")
        texts = [b.text for b in response.content if b.type == "text"]
        try:
            answer = shape.model_validate_json(texts[-1])
        except (IndexError, ValidationError) as e:
            raise BadAnswer(f"Claude's answer didn't have the right fields: {e}")
        return answer.model_dump(), "\n".join(seen)
