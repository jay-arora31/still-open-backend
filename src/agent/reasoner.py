from __future__ import annotations

import json

import structlog
from openai import AsyncOpenAI

from src.config import settings
from src.models import Features, Review, StatusLabel
from src.agent.prompts import REASONER_SYSTEM, REASONER_USER_TEMPLATE

log = structlog.get_logger(__name__)

_LABEL_ORDER = [
    StatusLabel.OPEN,
    StatusLabel.LIKELY_OPEN,
    StatusLabel.UNCERTAIN,
    StatusLabel.LIKELY_CLOSED,
    StatusLabel.CLOSED,
]


def _label_distance(a: StatusLabel, b: StatusLabel) -> int:
    return abs(_LABEL_ORDER.index(a) - _LABEL_ORDER.index(b))


def _format_reviews_for_prompt(reviews: list[Review], max_items: int = 10) -> str:
    lines = []
    for r in reviews[:max_items]:
        date_str = r.date.strftime("%Y-%m-%d") if r.date else "unknown date"
        rating_str = f"★{r.rating}" if r.rating else ""
        src = r.source
        snippet = (r.text or "")[:200]
        lines.append(f"[{date_str}] [{src}] {rating_str} {snippet}")
    return "\n".join(lines) if lines else "(no reviews)"


async def reason(
    name: str,
    city: str,
    features: Features,
    reviews: list[Review],
    prelim_label: StatusLabel,
    prelim_conf: float,
    rule_hint: str,
) -> tuple[StatusLabel, float, str]:
    """
    Call GPT-4o-mini to verify and refine the rule-based prediction.
    Falls back to prelim result if LLM fails.
    """
    client = AsyncOpenAI(api_key=settings.openai_api_key)

    evidence_text = _format_reviews_for_prompt(reviews, max_items=10)

    user_msg = REASONER_USER_TEMPLATE.format(
        name=name,
        city=city,
        prelim_label=prelim_label.value,
        prelim_conf=prelim_conf,
        rule_hint=rule_hint,
        business_status=features.business_status,
        days_since_last=features.days_since_last_review,
        r30=features.review_count_30d,
        r90=features.review_count_90d,
        r180=features.review_count_180d,
        closure_all=features.closure_keyword_hits,
        closure_recent=features.recent_closure_keyword_hits,
        news_closure=features.news_closure_signal,
        sentiment=round(features.sentiment_score_90d or 0.0, 3),
        evidence_text=evidence_text,
    )

    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": REASONER_SYSTEM},
                {"role": "user", "content": user_msg},
            ],
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=500,
            timeout=20.0,
        )

        raw = response.choices[0].message.content or "{}"
        parsed = json.loads(raw)

        llm_label = StatusLabel(parsed["status"])
        llm_conf = float(parsed.get("confidence", prelim_conf))
        llm_reasoning = parsed.get("reasoning", rule_hint)

        # Guardrail: LLM can only shift by 1 bucket without explicit closure quote
        dist = _label_distance(prelim_label, llm_label)
        closure_quoted = any(
            kw in llm_reasoning.lower()
            for kw in ["permanently closed", "shut down", "closed permanently"]
        )
        if dist > 1 and not closure_quoted:
            log.warning(
                "reasoner.guardrail_triggered",
                prelim=prelim_label,
                llm=llm_label,
                dist=dist,
            )
            llm_label = prelim_label  # revert to rule-based label

        log.info("reasoner.done", label=llm_label, confidence=llm_conf)
        return llm_label, llm_conf, llm_reasoning

    except Exception as exc:
        log.warning("reasoner.failed", error=str(exc))
        return prelim_label, prelim_conf, rule_hint
