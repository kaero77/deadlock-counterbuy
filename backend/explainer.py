"""Grounded explanation builder for Deadlock Counterbuy.

Design principle:
- Recommendations are NEVER invented by AI. They are selected and scored by the
  deterministic counter engine using verified item effects stored in SQLite.
- This layer turns those verified facts into crisp, beginner-friendly explanations
  ("Why buy it", "When to buy it", "Who it counters").
- Includes a clean ExplanationProvider interface so an optional free local model
  (e.g., Ollama) can be connected later to polish wording without inventing mechanics.
"""

from __future__ import annotations

from typing import Any, Protocol

from .config import THREAT_LABELS


class ExplanationProvider(Protocol):
    """Pluggable explanation generator interface."""

    name: str

    def explain(
        self,
        item: dict[str, Any],
        matched_threats: list[dict[str, Any]],
        countered_heroes: list[str],
        phase_bucket: str,
        build_focus: str,
    ) -> dict[str, str]: ...


class GroundedTemplateExplainer:
    """100% free, offline, hallucination-proof explanation generator."""

    name = "grounded_template"

    def explain(
        self,
        item: dict[str, Any],
        matched_threats: list[dict[str, Any]],
        countered_heroes: list[str],
        phase_bucket: str,
        build_focus: str,
    ) -> dict[str, str]:
        item_name = item["name"]
        slot_label = item.get("slot_type", "vitality").title()
        tier = item.get("tier")
        cost = item.get("cost")
        desc = (item.get("description") or "").strip()

        top_threats = matched_threats[:2]
        threat_names = [t["label"] for t in top_threats]

        if countered_heroes:
            if len(countered_heroes) == 1:
                who = countered_heroes[0]
            elif len(countered_heroes) == 2:
                who = f"{countered_heroes[0]} and {countered_heroes[1]}"
            else:
                who = f"{', '.join(countered_heroes[:-1])}, and {countered_heroes[-1]}"
        else:
            who = "the enemy team's overall damage/utility profile"

        if threat_names:
            why_lead = f"Directly addresses {' and '.join(threat_names)} from {who}."
        else:
            why_lead = f"Strong situational utility pick against {who}."

        evidence_parts: list[str] = []
        for threat in top_threats:
            reasons = threat.get("sources") or []
            if reasons:
                evidence_parts.append(f"{threat['short']}: {', '.join(reasons[:2])}")
        evidence_text = f" Verified signals: {' | '.join(evidence_parts)}." if evidence_parts else ""

        effect_text = f" Effect: {desc}" if desc else ""
        why = f"{why_lead}{effect_text}{evidence_text}".strip()

        # Timing guidance tied to verified cost/tier and threat urgency
        buy_timing = (item.get("buy_timing") or "").strip()
        price_note = f"{cost:,} Souls" if isinstance(cost, int) else (f"Tier {tier}" if tier else "Situational")
        if buy_timing:
            when = f"{buy_timing} ({slot_label}, {price_note})."
        elif phase_bucket == "early":
            when = f"Buy early in lane or first mid-game fight ({slot_label}, {price_note}) before enemies snowball."
        elif phase_bucket == "mid":
            when = f"Pick up in mid-game once enemy threats come online ({slot_label}, {price_note})."
        elif phase_bucket == "late":
            when = f"Core late-game answer for high-stakes teamfights ({slot_label}, {price_note})."
        else:
            when = f"Buy situationally when this threat dictates fights ({slot_label}, {price_note})."

        if build_focus != "balanced" and item.get("slot_type") == build_focus:
            when += f" Fits cleanly into your {build_focus.title()} investment track."

        # Build concise trigger cues
        threat_tags = [THREAT_LABELS[t["key"]]["short"] for t in top_threats if t["key"] in THREAT_LABELS]
        headline = f"{item_name} counters {' / '.join(threat_tags)}" if threat_tags else f"{item_name} — situational pick"

        return {
            "headline": headline,
            "why": why,
            "when": when,
            "who_it_counters": who,
            "explainer": self.name,
        }
