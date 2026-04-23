from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypedDict

import structlog
from langgraph.graph import END, START, StateGraph

from src.models import EvidenceItem, Features, Place, Prediction, Review, StatusLabel
from src.agent.resolver import resolve_place, fetch_place_by_id
from src.agent.fetchers import fetch_all_reviews
from src.agent.features import extract_features
from src.agent.predictor import predict_status
from src.agent.reasoner import reason
from src.utils.cache import cached
from src.utils.text import CLOSURE_PHRASES, count_phrase_hits

log = structlog.get_logger(__name__)


class AgentState(TypedDict):
    name: str
    city: str
    place_id: str | None        # optional — set when user picks a specific branch
    place: Place | None
    reviews: list[Review]
    source_counts: dict[str, int]
    low_evidence: bool
    features: Features | None
    prelim: tuple[StatusLabel, float, str] | None
    final: Prediction | None
    errors: list[str]


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

async def resolve_node(state: AgentState) -> AgentState:
    try:
        if state.get("place_id"):
            # User picked a specific branch — skip text search entirely
            place = await fetch_place_by_id(state["place_id"])
        else:
            place = await resolve_place(state["name"], state["city"])
        return {**state, "place": place}
    except Exception as exc:
        log.error("node.resolve.error", error=str(exc))
        return {**state, "errors": state["errors"] + [f"resolve: {exc}"]}


async def fetch_node(state: AgentState) -> AgentState:
    place = state.get("place")
    if place is None:
        return {**state, "reviews": [], "source_counts": {}, "low_evidence": True}
    try:
        reviews, source_counts, low_evidence = await fetch_all_reviews(
            place, state["name"], state["city"]
        )
        return {**state, "reviews": reviews, "source_counts": source_counts, "low_evidence": low_evidence}
    except Exception as exc:
        log.error("node.fetch.error", error=str(exc))
        return {
            **state,
            "reviews": [],
            "source_counts": {},
            "low_evidence": True,
            "errors": state["errors"] + [f"fetch: {exc}"],
        }


async def features_node(state: AgentState) -> AgentState:
    place = state.get("place")
    if place is None:
        # Create a dummy place for feature extraction
        place = Place(
            place_id="unknown",
            name=state["name"],
            address=state["city"],
            business_status="UNKNOWN",
        )
    try:
        features = extract_features(
            place,
            state["reviews"],
            state["source_counts"],
            state["low_evidence"],
        )
        return {**state, "features": features}
    except Exception as exc:
        log.error("node.features.error", error=str(exc))
        return {**state, "errors": state["errors"] + [f"features: {exc}"]}


async def predict_node(state: AgentState) -> AgentState:
    features = state.get("features")
    if features is None:
        return {
            **state,
            "prelim": (StatusLabel.UNCERTAIN, 0.2, "Feature extraction failed."),
        }
    try:
        prelim = predict_status(features)
        return {**state, "prelim": prelim}
    except Exception as exc:
        log.error("node.predict.error", error=str(exc))
        return {
            **state,
            "prelim": (StatusLabel.UNCERTAIN, 0.2, str(exc)),
            "errors": state["errors"] + [f"predict: {exc}"],
        }


async def reason_node(state: AgentState) -> AgentState:
    features = state.get("features")
    prelim = state.get("prelim")
    if features is None or prelim is None:
        return state
    try:
        prelim_label, prelim_conf, rule_hint = prelim
        final_label, final_conf, reasoning = await reason(
            name=state["name"],
            city=state["city"],
            features=features,
            reviews=state["reviews"],
            prelim_label=prelim_label,
            prelim_conf=prelim_conf,
            rule_hint=rule_hint,
        )
        return {**state, "prelim": (final_label, final_conf, reasoning)}
    except Exception as exc:
        log.error("node.reason.error", error=str(exc))
        return {**state, "errors": state["errors"] + [f"reason: {exc}"]}


def _build_evidence(reviews: list[Review]) -> list[EvidenceItem]:
    """Pick top 8 most relevant reviews as evidence items."""
    # Sort: most recent first, prefer reviews with closure keywords
    def review_rank(r: Review) -> tuple:
        closure_hit = count_phrase_hits(r.text, CLOSURE_PHRASES) > 0
        return (r.date or datetime.min.replace(tzinfo=timezone.utc), closure_hit)

    sorted_reviews = sorted(reviews, key=review_rank, reverse=True)
    evidence: list[EvidenceItem] = []
    seen_sources: set[str] = set()

    for r in sorted_reviews:
        if len(evidence) >= 8:
            break
        closure_hit = count_phrase_hits(r.text, CLOSURE_PHRASES) > 0
        positive_signal = (r.rating or 3) >= 4 and not closure_hit

        if closure_hit:
            signal = "closure_hint"
        elif positive_signal:
            signal = "positive"
        elif (r.rating or 3) <= 2:
            signal = "negative"
        else:
            signal = "neutral"

        date_str = r.date.strftime("%Y-%m-%d") if r.date else None
        evidence.append(
            EvidenceItem(
                source=r.source,
                url=r.url,
                date=date_str,
                snippet=(r.text or "")[:300],
                signal=signal,
            )
        )
        seen_sources.add(r.source)

    return evidence


async def respond_node(state: AgentState) -> AgentState:
    prelim = state.get("prelim") or (StatusLabel.UNCERTAIN, 0.2, "No prediction available.")
    final_label, final_conf, reasoning = prelim

    features = state.get("features")
    reviews = state.get("reviews", [])
    errors = state.get("errors", [])

    last_review_date: str | None = None
    if features and features.days_since_last_review is not None:
        from datetime import timedelta
        last_dt = datetime.now(timezone.utc) - timedelta(days=features.days_since_last_review)
        last_review_date = last_dt.strftime("%Y-%m-%d")

    error_note = "; ".join(errors) if errors else None

    prediction = Prediction(
        restaurant=state["name"],
        city=state["city"],
        status=final_label,
        confidence=final_conf,
        reasoning=reasoning,
        evidence=_build_evidence(reviews),
        last_review_date=last_review_date,
        review_volume_last_90d=features.review_count_90d if features else 0,
        generated_at=datetime.now(timezone.utc).isoformat(),
        low_evidence=state.get("low_evidence", False),
        error=error_note,
    )

    return {**state, "final": prediction}


# ---------------------------------------------------------------------------
# Build graph
# ---------------------------------------------------------------------------

def _build_graph() -> Any:
    graph = StateGraph(AgentState)
    # Node names must not clash with AgentState keys.
    # Prefixing with "step_" avoids the LangGraph reservation check.
    graph.add_node("step_resolve", resolve_node)
    graph.add_node("step_fetch", fetch_node)
    graph.add_node("step_features", features_node)
    graph.add_node("step_predict", predict_node)
    graph.add_node("step_reason", reason_node)
    graph.add_node("step_respond", respond_node)

    graph.add_edge(START, "step_resolve")
    graph.add_edge("step_resolve", "step_fetch")
    graph.add_edge("step_fetch", "step_features")
    graph.add_edge("step_features", "step_predict")
    graph.add_edge("step_predict", "step_reason")
    graph.add_edge("step_reason", "step_respond")
    graph.add_edge("step_respond", END)

    return graph.compile()


_graph = _build_graph()


@cached()
async def run_agent(name: str, city: str, place_id: str | None = None) -> Prediction:
    """Top-level entry point. Cached by (name, city, place_id) for 6h."""
    log.info("agent.run", name=name, city=city, place_id=place_id)
    initial_state: AgentState = {
        "name": name.strip(),
        "city": city.strip(),
        "place_id": place_id,
        "place": None,
        "reviews": [],
        "source_counts": {},
        "low_evidence": False,
        "features": None,
        "prelim": None,
        "final": None,
        "errors": [],
    }
    final_state = await _graph.ainvoke(initial_state)
    result = final_state.get("final")
    if result is None:
        result = Prediction(
            restaurant=name,
            city=city,
            status=StatusLabel.UNCERTAIN,
            confidence=0.1,
            reasoning="Agent pipeline failed to produce a result.",
            error="; ".join(final_state.get("errors", [])),
        )
    log.info("agent.done", status=result.status, confidence=result.confidence)
    return result
