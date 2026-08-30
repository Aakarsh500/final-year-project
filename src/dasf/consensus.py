from __future__ import annotations

from collections import defaultdict

from dasf.schemas import (
    AgentFinding,
    AnalyticsTier,
    ConsensusResult,
    DataProfile,
    EvidenceItem,
    ParadigmDecision,
    SafetyNotice,
    TierResult,
)


class ConsensusEngine:
    version = "consensus-1.0"

    def build(
        self,
        findings: list[AgentFinding],
        profile: DataProfile,
        decision: ParadigmDecision,
        safety: SafetyNotice,
    ) -> ConsensusResult:
        by_tier: dict[AnalyticsTier, list[AgentFinding]] = defaultdict(list)
        for finding in findings:
            by_tier[finding.tier].append(finding)
        conflicts = self._conflicts(findings)
        abstentions = [f"{item.role}: {item.summary}" for item in findings if item.abstained]
        results = [
            self._tier(AnalyticsTier.DESCRIPTIVE, by_tier[AnalyticsTier.DESCRIPTIVE], profile, safety),
            self._tier(AnalyticsTier.DIAGNOSTIC, by_tier[AnalyticsTier.DIAGNOSTIC], profile, safety),
            self._tier(AnalyticsTier.PREDICTIVE, by_tier[AnalyticsTier.PREDICTIVE], profile, safety),
            self._tier(AnalyticsTier.PRESCRIPTIVE, by_tier[AnalyticsTier.PRESCRIPTIVE], profile, safety),
        ]
        usable = [item.confidence for item in results if item.status not in {"abstained", "escalated"}]
        overall = sum(usable) / len(usable) if usable else 0.1
        overall *= 1 - 0.08 * len(conflicts)
        overall *= 1 - 0.25 * profile.uncertainty_score
        overall = max(0.03, min(0.95, overall))
        return ConsensusResult(
            tier_results=results,
            overall_confidence=round(overall, 3),
            conflicts=conflicts,
            abstentions=abstentions,
            summary=(
                f"The coordinator completed a {decision.selected.value} workflow with {len(findings)} agent findings. "
                f"Overall evidence confidence is {overall:.0%}; {len(conflicts)} conflicts and "
                f"{len(abstentions)} abstentions remain visible."
            ),
        )

    def _tier(
        self,
        tier: AnalyticsTier,
        findings: list[AgentFinding],
        profile: DataProfile,
        safety: SafetyNotice,
    ) -> TierResult:
        active = [item for item in findings if not item.abstained]
        if tier is AnalyticsTier.PREDICTIVE and not active:
            return TierResult(
                tier=tier,
                headline="Prediction abstained",
                summary="No compatible, available benchmark model produced a score.",
                key_points=[item.summary for item in findings] or ["Insufficient model artifact or feature coverage."],
                evidence=[],
                confidence=0.05,
                status="abstained",
                next_questions=["Are the required benchmark features and trained artifacts available?"],
            )
        if tier is AnalyticsTier.PRESCRIPTIVE and safety.emergency_escalation:
            actions = [action for item in findings for action in item.suggested_actions]
            return TierResult(
                tier=tier,
                headline="Safety escalation",
                summary="Urgent human assessment takes precedence over the research workflow.",
                key_points=_dedupe([*safety.reasons, *actions])[:8],
                evidence=_dedupe_evidence([evidence for item in findings for evidence in item.evidence]),
                confidence=0.95,
                status="escalated",
                next_questions=[],
            )
        if not active:
            return TierResult(
                tier=tier,
                headline=f"{tier.value.title()} analysis unavailable",
                summary="All assigned agents abstained or failed.",
                key_points=[item.summary for item in findings],
                evidence=[],
                confidence=0.05,
                status="abstained",
            )

        confidence = sum(item.confidence for item in active) / len(active)
        confidence *= 0.65 + 0.35 * profile.quality_score
        evidence = _dedupe_evidence([item for finding in active for item in finding.evidence])
        actions = _dedupe([action for finding in active for action in finding.suggested_actions])
        key_points = _dedupe([finding.summary for finding in active] + actions)[:8]
        summary = " ".join(finding.summary for finding in active[:3])
        status = "partial" if any(item.abstained for item in findings) or profile.uncertainty_score > 0.55 else "complete"
        headlines = {
            AnalyticsTier.DESCRIPTIVE: "What the case contains",
            AnalyticsTier.DIAGNOSTIC: "What the evidence may support",
            AnalyticsTier.PREDICTIVE: "What benchmark models estimate",
            AnalyticsTier.PRESCRIPTIVE: "What should be reviewed next",
        }
        questions = self._questions(tier, profile, findings)
        return TierResult(
            tier=tier,
            headline=headlines[tier],
            summary=summary,
            key_points=key_points,
            evidence=evidence[:20],
            confidence=round(max(0.03, min(0.95, confidence)), 3),
            status=status,
            next_questions=questions,
        )

    def _conflicts(self, findings: list[AgentFinding]) -> list[str]:
        scores = [(item.model_name, item.score) for item in findings if item.score is not None]
        conflicts: list[str] = []
        if len(scores) >= 2:
            values = [value for _, value in scores if value is not None]
            if max(values) - min(values) > 0.35:
                conflicts.append("Supported benchmark models differ by more than 35 percentage points.")
        if any("unit" in limitation.casefold() for item in findings for limitation in item.limitations):
            conflicts.append("At least one finding depends on unresolved measurement units or source validation.")
        return _dedupe(conflicts)

    def _questions(
        self, tier: AnalyticsTier, profile: DataProfile, findings: list[AgentFinding]
    ) -> list[str]:
        questions: list[str] = []
        if profile.missing_critical_fields:
            questions.append("Can the missing baseline context be collected or verified?")
        if profile.range_issues:
            questions.append("Are flagged values and units correct at the source?")
        if tier in {AnalyticsTier.DIAGNOSTIC, AnalyticsTier.PREDICTIVE}:
            questions.append("Which findings contradict the leading evidence cluster?")
        if any(item.abstained for item in findings):
            questions.append("What additional data would let the abstaining agent answer safely?")
        return _dedupe(questions)[:4]


def _dedupe(items: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        key = item.casefold()
        if item and key not in seen:
            seen.add(key)
            result.append(item)
    return result


def _dedupe_evidence(items: list[EvidenceItem]) -> list[EvidenceItem]:
    result: list[EvidenceItem] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        key = (item.feature.casefold(), item.interpretation.casefold())
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result

