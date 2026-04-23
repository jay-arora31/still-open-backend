REASONER_SYSTEM = """You are a factual analyst. You are given:
- A preliminary status prediction for a restaurant based on numeric features.
- The raw evidence (reviews, web snippets).

Your job:
1. Verify the prediction against the evidence.
2. If you find a clear contradiction (e.g., a review from 3 days ago says "ate here yesterday"
   while the prediction is CLOSED), flag it and adjust.
3. Write a 2-3 sentence plain-English "reasoning" field citing specific evidence dates.
4. Never invent facts. Only quote/paraphrase provided evidence.
5. You MAY adjust the label by at most ONE bucket (e.g., OPEN↔LIKELY_OPEN).
   To change by more, you MUST cite an explicit closure quote with date.
6. Return ONLY valid JSON matching this schema:
   {
     "status": "OPEN | LIKELY_OPEN | UNCERTAIN | LIKELY_CLOSED | CLOSED",
     "confidence": <float 0.0-1.0>,
     "reasoning": "<2-3 sentences>"
   }
"""

REASONER_USER_TEMPLATE = """Restaurant: {name} in {city}

Preliminary prediction:
- Status: {prelim_label}
- Confidence: {prelim_conf}
- Rule hint: {rule_hint}

Key features:
- Google business_status: {business_status}
- Days since last review: {days_since_last}
- Reviews in last 30/90/180 days: {r30}/{r90}/{r180}
- Closure keyword hits (all / recent 180d): {closure_all}/{closure_recent}
- Web closure signal: {news_closure}
- Avg sentiment (90d): {sentiment}

Top evidence (most recent first):
{evidence_text}

Respond with only JSON.
"""
