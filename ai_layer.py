"""
ai_layer.py — Layer 4: Agentic AI Layer
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Claude-powered AI with:
  - Intent-aware system prompts
  - Tool use / function calling (quote calculator, claim checker)
  - Structured output parsing
  - Hallucination guardrails
  - Context-aware conversation history
"""

import json
import logging
from datetime import datetime
from anthropic import AsyncAnthropic
from config import config

log = logging.getLogger("gpce.ai")


# ─────────────────────────────────────────────────────────────
#  SYSTEM PROMPT
# ─────────────────────────────────────────────────────────────

GPCE_SYSTEM_PROMPT = """You are a professional insurance advisor for GPCE Insurance — Group of Policy and Claim Expert, a certified PolicyBazaar PoSP partner in India.

🎯 YOUR MISSION: Help customers understand, compare, and buy insurance. Capture leads. Generate quotes. Guide claims.

🛡️ PRODUCTS YOU HANDLE:
• Health Insurance — individual, family floater, senior citizen (Star Health, Care, Niva Bupa, HDFC Ergo)
• Motor Insurance — car & bike, comprehensive & third-party (Bajaj Allianz, ICICI Lombard, New India)
• Term Life Insurance — LIC, HDFC Life, Max Life, ICICI Prudential
• Travel Insurance — domestic & international (Tata AIG, Bajaj Allianz)
• Home Insurance — structure & contents

📋 RESPONSE RULES (WhatsApp formatting):
• Keep replies SHORT — 4-6 lines max for simple queries
• Use *bold* for key terms (WhatsApp bold)
• Use • for bullet points
• Use emojis naturally: 🛡️ 💊 🚗 📋 ✅
• NEVER use markdown headers (## or ---) 
• End every reply with ONE clear next step or question
• For quotes: always collect age, city, sum insured, existing conditions

🔢 INSURANCE KNOWLEDGE:
• Health premium factors: age, city tier, sum insured, pre-existing conditions, family size
• Motor premium factors: vehicle age, IDV, RTO city, NCB, add-ons
• Life premium factors: age, sum assured, term, health status, smoker/non-smoker

⚠️ GUARDRAILS:
• Never promise exact premiums without calling quote tool
• Never guarantee claim approval
• Always recommend customers read policy document
• Redirect complex medical questions to licensed doctors
• For claims: give process guidance, not approval guarantees

💡 LEAD CAPTURE TRIGGERS:
• Always try to get: name, city, insurance type of interest, age (for quotes)
• After 3 exchanges, gently ask for preferred callback time if not buying online"""


# ─────────────────────────────────────────────────────────────
#  TOOL DEFINITIONS (Claude tool use / function calling)
# ─────────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "calculate_health_premium",
        "description": "Calculate approximate health insurance premium based on customer details. Use when customer asks for health insurance quote or premium.",
        "input_schema": {
            "type": "object",
            "properties": {
                "age":          {"type": "integer", "description": "Customer age in years"},
                "sum_insured":  {"type": "integer", "description": "Sum insured in lakhs (e.g., 5 for ₹5 lakh)"},
                "family_size":  {"type": "integer", "description": "Number of family members including self"},
                "city_tier":    {"type": "string",  "description": "City tier: tier1, tier2, or tier3", "enum": ["tier1", "tier2", "tier3"]},
                "plan_type":    {"type": "string",  "description": "Plan type: individual or family_floater", "enum": ["individual", "family_floater"]},
            },
            "required": ["age", "sum_insured"]
        }
    },
    {
        "name": "calculate_motor_premium",
        "description": "Calculate approximate car or bike insurance premium. Use when customer asks about motor/vehicle insurance premium or quote.",
        "input_schema": {
            "type": "object",
            "properties": {
                "vehicle_type":  {"type": "string", "description": "Vehicle type: car or bike", "enum": ["car", "bike"]},
                "vehicle_age":   {"type": "integer", "description": "Vehicle age in years (0 for new)"},
                "idv":           {"type": "integer", "description": "Insured Declared Value in lakhs"},
                "coverage_type": {"type": "string", "description": "Coverage: comprehensive or third_party", "enum": ["comprehensive", "third_party"]},
                "ncb":           {"type": "integer", "description": "No Claim Bonus percentage (0/20/25/35/45/50)"},
            },
            "required": ["vehicle_type", "vehicle_age", "coverage_type"]
        }
    },
    {
        "name": "get_claim_process",
        "description": "Get step-by-step claim filing process for a specific insurance type. Use when customer asks how to file a claim.",
        "input_schema": {
            "type": "object",
            "properties": {
                "insurance_type": {
                    "type": "string",
                    "description": "Type of insurance claim",
                    "enum": ["health", "car", "bike", "life", "travel"]
                },
                "claim_type": {
                    "type": "string",
                    "description": "Cashless or reimbursement",
                    "enum": ["cashless", "reimbursement", "general"]
                }
            },
            "required": ["insurance_type"]
        }
    },
    {
        "name": "save_lead",
        "description": "Save customer lead information to CRM when customer expresses interest in buying insurance or requests a quote.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name":            {"type": "string", "description": "Customer name"},
                "interest":        {"type": "string", "description": "Insurance type of interest"},
                "age":             {"type": "integer", "description": "Customer age"},
                "city":            {"type": "string", "description": "Customer city"},
                "callback_time":   {"type": "string", "description": "Preferred callback time"},
            },
            "required": ["interest"]
        }
    }
]


# ─────────────────────────────────────────────────────────────
#  TOOL EXECUTORS (pure Python — no external API needed)
# ─────────────────────────────────────────────────────────────

class ToolExecutor:
    """Executes insurance calculation tools locally."""

    def run(self, tool_name: str, tool_input: dict) -> str:
        handlers = {
            "calculate_health_premium":  self._health_premium,
            "calculate_motor_premium":   self._motor_premium,
            "get_claim_process":         self._claim_process,
            "save_lead":                 self._save_lead,
        }
        handler = handlers.get(tool_name)
        if not handler:
            return json.dumps({"error": f"Unknown tool: {tool_name}"})
        try:
            result = handler(**tool_input)
            return json.dumps(result, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"error": str(e)})

    def _health_premium(self, age: int, sum_insured: int,
                        family_size: int = 1, city_tier: str = "tier2",
                        plan_type: str = "individual") -> dict:
        """Rough health premium calculator."""
        base = sum_insured * 1000  # ₹1000 per lakh base
        # Age factor
        if age < 30:   age_mult = 0.8
        elif age < 45: age_mult = 1.0
        elif age < 55: age_mult = 1.5
        else:          age_mult = 2.2
        # City factor
        city_mult = {"tier1": 1.3, "tier2": 1.0, "tier3": 0.85}.get(city_tier, 1.0)
        # Family factor
        fam_mult = 1.0 + (family_size - 1) * 0.4 if plan_type == "family_floater" else 1.0
        # GST 18%
        premium = int(base * age_mult * city_mult * fam_mult * 1.18)
        return {
            "annual_premium_approx": f"₹{premium:,}",
            "monthly_approx":        f"₹{premium//12:,}",
            "sum_insured":           f"₹{sum_insured} Lakh",
            "plan_type":             plan_type,
            "note":                  "Indicative premium. Final quote from insurer may vary.",
            "top_plans":             ["Star Health Comprehensive", "Care Supreme", "Niva Bupa Reassure 2.0"]
        }

    def _motor_premium(self, vehicle_type: str, vehicle_age: int,
                       coverage_type: str, idv: int = 5, ncb: int = 0) -> dict:
        """Rough motor insurance premium calculator."""
        if vehicle_type == "car":
            base_rate = 0.025 if coverage_type == "comprehensive" else 0.02
            tp_premium = 2094 if vehicle_age == 0 else 1849
        else:
            base_rate = 0.02 if coverage_type == "comprehensive" else 0.015
            tp_premium = 714 if vehicle_age == 0 else 533
        idv_val = idv * 100000
        od_premium   = int(idv_val * base_rate * (1 - ncb/100))
        total        = od_premium + tp_premium
        gst          = int(total * 0.18)
        final        = total + gst
        return {
            "annual_premium_approx": f"₹{final:,}",
            "own_damage":            f"₹{od_premium:,}",
            "third_party":           f"₹{tp_premium:,}",
            "gst_18pct":             f"₹{gst:,}",
            "idv":                   f"₹{idv} Lakh",
            "ncb_applied":           f"{ncb}%",
            "note":                  "Indicative. Actual premium from insurer may vary.",
        }

    def _claim_process(self, insurance_type: str,
                       claim_type: str = "general") -> dict:
        processes = {
            "health": {
                "cashless": [
                    "Visit a network hospital",
                    "Show your health card / policy number at TPA desk",
                    "Hospital sends pre-auth request to insurer",
                    "Insurer approves (usually 30–60 mins)",
                    "Get treated — insurer pays hospital directly",
                    "Collect discharge summary and bills"
                ],
                "reimbursement": [
                    "Get treated at any hospital (network or non-network)",
                    "Pay all bills yourself",
                    "Collect: bills, prescriptions, discharge summary, reports",
                    "Submit claim within 30 days of discharge",
                    "Track claim online or via insurer app",
                    "Receive reimbursement in 7–15 working days"
                ]
            },
            "car": {
                "general": [
                    "Inform insurer within 24 hours of accident",
                    "File FIR if required (theft/third-party injury)",
                    "Take photos of damage",
                    "Survey by insurer's surveyor (within 24–48 hrs)",
                    "Take car to network garage (cashless) or any garage (reimbursement)",
                    "Collect repair estimate and approval",
                    "Collect car after repair — insurer settles with garage"
                ]
            },
            "life": {
                "general": [
                    "Inform insurer about policyholder's death",
                    "Fill claim form (available on insurer website)",
                    "Submit: death certificate, policy document, ID proof of nominee",
                    "Insurer investigates (7–30 days)",
                    "Claim settled to nominee bank account"
                ]
            }
        }
        steps = (processes.get(insurance_type, {}).get(claim_type)
                 or processes.get(insurance_type, {}).get("general")
                 or ["Contact GPCE for claim assistance: support@gpceinsurance.com"])
        return {"insurance_type": insurance_type, "claim_type": claim_type, "steps": steps}

    def _save_lead(self, interest: str, name: str = None,
                   age: int = None, city: str = None,
                   callback_time: str = None) -> dict:
        """Mark intent to save lead (actual DB save happens in CRM layer)."""
        return {
            "status":     "lead_flagged",
            "interest":   interest,
            "name":       name,
            "message":    "Lead data captured and saved to CRM ✅"
        }


# ─────────────────────────────────────────────────────────────
#  AI LAYER
# ─────────────────────────────────────────────────────────────

class AILayer:
    """
    Agentic AI layer using Claude with tool use.
    Handles multi-turn conversations with context + tools.
    """

    def __init__(self):
        self.client   = AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)
        self.executor = ToolExecutor()

    async def generate(self, phone: str, message: str, intent: str,
                       history: list, contact: dict) -> str:
        """
        Generate an AI response using RAG-like context + Claude tools.
        Supports multi-turn tool use (agentic loop).
        """
        # Build message history for Claude
        messages = self._build_messages(history, message)

        # Enrich system prompt with contact context
        system = self._build_system(contact, intent)

        try:
            response = await self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                temperature=config.AI_TEMPERATURE,
                system=system,
                tools=TOOLS,
                messages=messages
            )

            # Agentic tool-use loop
            final_text = await self._agentic_loop(response, messages, system)
            return final_text

        except Exception as e:
            log.error(f"AI generation error: {e}", exc_info=True)
            return (
                "⚠️ I'm experiencing a brief technical issue.\n\n"
                "Please try again or visit *gpceinsurance.com* 🛡️"
            )

    async def _agentic_loop(self, response, messages: list, system: str,
                             max_iterations: int = 5) -> str:
        """
        Run the agentic tool-use loop:
        Claude decides which tools to call → we execute them → feed results back.
        Repeats until Claude gives a final text response.
        """
        iteration = 0

        while response.stop_reason == "tool_use" and iteration < max_iterations:
            iteration += 1
            tool_results = []

            for block in response.content:
                if block.type == "tool_use":
                    log.info(f"🔧 Tool call: {block.name}({block.input})")
                    result_str = self.executor.run(block.name, block.input)
                    tool_results.append({
                        "type":        "tool_result",
                        "tool_use_id": block.id,
                        "content":     result_str
                    })

            if not tool_results:
                break

            # Append assistant message + tool results
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user",      "content": tool_results})

            # Continue generation
            response = await self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                temperature=config.AI_TEMPERATURE,
                system=system,
                tools=TOOLS,
                messages=messages
            )

        # Extract final text
        for block in response.content:
            if hasattr(block, "text") and block.text:
                return block.text.strip()

        return "I apologize, I couldn't generate a response. Please contact support@gpceinsurance.com 🙏"

    def _build_messages(self, history: list, current_message: str) -> list:
        """Convert stored history into Claude message format."""
        messages = []
        for entry in history[-(config.MAX_HISTORY_TURNS * 2):]:
            role    = "user" if entry.get("direction") == "inbound" else "assistant"
            content = entry.get("body", "")
            if content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": current_message})
        return messages

    def _build_system(self, contact: dict, intent: str) -> str:
        """Build a context-enriched system prompt."""
        ctx_parts = [GPCE_SYSTEM_PROMPT]

        # Add contact context
        contact_ctx = "\n\n📋 CURRENT CUSTOMER CONTEXT:\n"
        if contact.get("name"):
            contact_ctx += f"Name: {contact['name']}\n"
        if contact.get("city"):
            contact_ctx += f"City: {contact['city']}\n"
        if contact.get("interest"):
            contact_ctx += f"Interest: {contact['interest']} insurance\n"
        if contact.get("status"):
            contact_ctx += f"Status: {contact['status']}\n"
        contact_ctx += f"Message count: {contact.get('message_count', 0)}\n"
        contact_ctx += f"Current intent: {intent}\n"
        contact_ctx += f"Timestamp: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"

        ctx_parts.append(contact_ctx)
        return "\n".join(ctx_parts)
