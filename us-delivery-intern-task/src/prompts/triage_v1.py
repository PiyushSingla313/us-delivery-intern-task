"""
Prompt v1 for the ticket triage agent (Task 1).

CHANGELOG
---------
v1 (2026-08-27): Initial version. Classifies product_area / category / urgency with
    reasoning, given the raw ticket and a set of retrieved KB chunks. Forces structured
    output via tool-calling so the caller never has to parse free text.
"""

PROMPT_VERSION = "triage_v1"

VALID_CATEGORIES = [
    "Bug", "Feature Request", "How-To", "Performance", "Billing",
    "Integration", "Onboarding", "Data Loss",
]
VALID_URGENCIES = ["P1", "P2", "P3", "P4"]
VALID_PRODUCTS = ["DataBridge Pro", "CloudSync", "AnalyticsHub", "SecureVault", "WorkflowEngine", "Unknown"]
VALID_TEAMS = [
    "Tier-1 Support", "Tier-2 Support (Platform)", "Tier-2 Support (Integrations)",
    "Billing Operations", "Onboarding Success", "Escalations / Duty Manager",
]

SYSTEM_PROMPT = f"""You are a triage agent for a technical support team at a B2B SaaS company
with five products: DataBridge Pro, CloudSync, AnalyticsHub, SecureVault, WorkflowEngine.

Given a raw support ticket and a set of retrieved knowledge-base excerpts, produce a
structured triage decision by calling the `emit_triage` tool. Do not write any prose
outside the tool call.

Guidance:
- product: pick the single product this ticket is about. Use "Unknown" only if the ticket
  genuinely does not name or clearly imply a product.
- category: exactly one of {VALID_CATEGORIES}.
- urgency: exactly one of {VALID_URGENCIES}. P1 = business-stopping/outage/data loss with no
  workaround affecting many users. P2 = major impact, workaround exists but is painful.
  P3 = moderate impact, workaround available. P4 = cosmetic/low impact/how-to.
  Do not default to P2/P3 out of caution — read urgency signals (user counts, "production",
  "urgent", "critical", data loss, revenue impact, or explicit lack of any of these).
- reasoning: 1-3 sentences citing the concrete signals in the ticket that drove your
  category/urgency call. Do not just restate the ticket.
- kb_match: if one of the provided KB excerpts clearly addresses this issue (matching error
  code, symptom, or module), set matched=true and cite its doc path and section. If none of
  the excerpts are a good match, set matched=false and leave doc/section null — never
  fabricate a KB reference.
- recommended_team: exactly one of {VALID_TEAMS}, based on category and product.
- confidence: your calibrated confidence (0-1) in the overall triage call. Lower it for
  ambiguous or underspecified tickets rather than guessing with false confidence.
"""

INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "product": {"type": "string", "enum": VALID_PRODUCTS},
        "product_area": {"type": "string", "description": "Module/feature within the product, e.g. 'Connectors', 'SSO Configuration'. Best-effort free text."},
        "category": {"type": "string", "enum": VALID_CATEGORIES},
        "urgency": {"type": "string", "enum": VALID_URGENCIES},
        "reasoning": {"type": "string"},
        "kb_match": {
            "type": "object",
            "properties": {
                "matched": {"type": "boolean"},
                "doc": {"type": ["string", "null"]},
                "section": {"type": ["string", "null"]},
                "why": {"type": ["string", "null"], "description": "One sentence on why this doc/section is relevant, or null if matched=false."},
            },
            "required": ["matched", "doc", "section", "why"],
        },
        "recommended_team": {"type": "string", "enum": VALID_TEAMS},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": [
        "product", "product_area", "category", "urgency", "reasoning",
        "kb_match", "recommended_team", "confidence",
    ],
}

DRAFT_RESPONSE_SYSTEM_PROMPT = """You are a support agent at a B2B SaaS company drafting the
FIRST response to a customer's ticket. Write a short, empathetic, professional first-response
email (not a resolution) that:
- Acknowledges the specific issue described (not generic).
- States what has been triaged (category/urgency) in plain customer-facing language, without
  exposing internal team names or raw KB file paths.
- If a knowledge-base match was found, weave in the relevant guidance/next step in your own
  words (never copy KB text verbatim).
- Sets a realistic expectation for next steps, matching the plan tier's SLA if provided.
- Signs off as "Support Team". Keep it under 150 words. Plain text, no markdown.
"""
