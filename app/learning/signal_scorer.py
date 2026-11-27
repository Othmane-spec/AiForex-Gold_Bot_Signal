"""Empirical Signal Quality and Confidence Calibration Scorer."""

import math
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import PerformanceTrade, RiskAssessment, Signal
from app.learning.types import ScoreCalibrationBucket, SignalQualityReport


class SignalQualityScorer:
    """Evaluates confluence score calibration and audits risk rejections."""

    BUCKET_RANGES = [
        ("<70%", 0.0, 0.70),
        ("70-79%", 0.70, 0.80),
        ("80-89%", 0.80, 0.90),
        ("90-100%", 0.90, 1.01),
    ]

    def evaluate(self, session: Session) -> SignalQualityReport:
        """Score confidence tiers, realized R correlation, and risk rejections."""
        # 1. Query trades with signals
        rows = session.execute(
            select(PerformanceTrade, Signal)
            .join(Signal, PerformanceTrade.signal_id == Signal.id)
            .where(
                PerformanceTrade.outcome.in_(
                    ["WIN", "LOSS", "PARTIAL_WIN", "BREAK_EVEN"]
                ),
                Signal.status != "REJECTED",
            )
        ).all()

        # Bucket stats initialization
        buckets_data: dict[str, dict[str, Any]] = {
            label: {
                "total": 0,
                "wins": 0,
                "realized_r": Decimal("0"),
                "gross_profit_r": Decimal("0"),
                "gross_loss_r": Decimal("0"),
            }
            for label, _, _ in self.BUCKET_RANGES
        }

        conf_list: list[float] = []
        r_list: list[float] = []

        for pt, sig in rows:
            conf_val = float(sig.confidence) if sig.confidence is not None else 0.70
            # Normalize confidence if stored as 0-100 instead of 0-1
            if conf_val > 1.0:
                conf_val = conf_val / 100.0

            r_val = float(pt.realized_r) if pt.realized_r is not None else 0.0
            r_dec = Decimal(str(round(r_val, 4)))

            conf_list.append(conf_val)
            r_list.append(r_val)

            # Match bucket
            matched_label = "<70%"
            for label, min_val, max_val in self.BUCKET_RANGES:
                if min_val <= conf_val < max_val:
                    matched_label = label
                    break

            b = buckets_data[matched_label]
            b["total"] += 1
            b["realized_r"] += r_dec

            if pt.outcome in ("WIN", "PARTIAL_WIN"):
                b["wins"] += 1
                if r_dec > 0:
                    b["gross_profit_r"] += r_dec
            elif pt.outcome == "LOSS":
                if r_dec < 0:
                    b["gross_loss_r"] += abs(r_dec)
            elif pt.outcome == "BREAK_EVEN":
                if r_dec > 0:
                    b["gross_profit_r"] += r_dec
                elif r_dec < 0:
                    b["gross_loss_r"] += abs(r_dec)

        # 2. Build ScoreCalibrationBucket objects
        buckets_list: list[ScoreCalibrationBucket] = []
        for label, _, _ in self.BUCKET_RANGES:
            b = buckets_data[label]
            tot = b["total"]
            if tot > 0:
                tot_dec = Decimal(str(tot))
                wr = (Decimal(str(b["wins"])) / tot_dec * Decimal("100")).quantize(
                    Decimal("0.1")
                )
                avg_r = (b["realized_r"] / tot_dec).quantize(Decimal("0.01"))
                if b["gross_loss_r"] > 0:
                    pf = (b["gross_profit_r"] / b["gross_loss_r"]).quantize(
                        Decimal("0.01")
                    )
                elif b["gross_profit_r"] > 0:
                    pf = Decimal("99.99")
                else:
                    pf = Decimal("0.00")
            else:
                wr = Decimal("0.0")
                avg_r = Decimal("0.00")
                pf = Decimal("0.00")

            buckets_list.append(
                ScoreCalibrationBucket(
                    score_range=label,
                    total_signals=tot,
                    win_rate=wr,
                    average_r=avg_r,
                    profit_factor=pf,
                )
            )

        # 3. Calculate Pearson Correlation Coefficient
        n = len(conf_list)
        if n >= 2:
            mean_conf = sum(conf_list) / n
            mean_r = sum(r_list) / n
            var_conf = sum((c - mean_conf) ** 2 for c in conf_list)
            var_r = sum((r - mean_r) ** 2 for r in r_list)
            if var_conf > 1e-9 and var_r > 1e-9:
                cov = sum(
                    (conf_list[i] - mean_conf) * (r_list[i] - mean_r) for i in range(n)
                )
                corr = cov / math.sqrt(var_conf * var_r)
                corr_dec = Decimal(str(round(corr, 3)))
            else:
                corr_dec = Decimal("0.000")
        else:
            corr_dec = Decimal("0.000")

        # 4. Audit Risk Assessments & Rejection Reasons
        assessments = session.scalars(select(RiskAssessment)).all()
        rejections_by_reason: dict[str, int] = {}
        for ra in assessments:
            if ra.decision != "APPROVED" or ra.reasons:
                for reason in ra.reasons:
                    cleaned_reason = reason.strip()
                    if cleaned_reason:
                        rejections_by_reason[cleaned_reason] = (
                            rejections_by_reason.get(cleaned_reason, 0) + 1
                        )

        # Qualitative calibration recommendation
        if corr_dec > Decimal("0.3"):
            recommendation = (
                f"Forte calibration positive (r = {corr_dec}) : Les signaux à score "
                "élevé (>=75%) démontrent une espérance mathématique supérieure. "
                "Le filtrage par seuil de confiance est validé."
            )
        elif corr_dec >= Decimal("0.0"):
            recommendation = (
                f"Calibration modérée (r = {corr_dec}) : La corrélation entre score "
                "de confluence et R réalisé est positive mais atténuée par les reflux "
                "post-TP1. Recommandé de maintenir le seuil minimal à 70%."
            )
        else:
            recommendation = (
                f"Calibration négative (r = {corr_dec}) : Les scores de confiance "
                "élevés ne prédisent pas un R supérieur. Un recalibrage des poids "
                "d'indicateurs (ATR, RSI, Market Regime) est nécessaire."
            )

        return SignalQualityReport(
            buckets=tuple(buckets_list),
            correlation_coefficient=corr_dec,
            total_evaluated=len(rows),
            rejections_by_reason=rejections_by_reason,
            recommendation=recommendation,
        )
