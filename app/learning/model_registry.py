"""Human-governed model registry."""

from app.learning.types import EvaluationResult, ModelRecord


class ModelRegistry:
    """Prevent unapproved candidates from reaching staging or production."""

    def __init__(self) -> None:
        self._models: dict[str, ModelRecord] = {}
        self._staging_model_id: str | None = None

    def register(
        self, model_id: str, dataset_version: str, evaluation: EvaluationResult
    ) -> ModelRecord:
        """Register a candidate with its evaluation evidence."""
        if not model_id or not dataset_version:
            raise ValueError("model ID and dataset version are required")
        if model_id in self._models:
            raise ValueError(f"model already registered: {model_id}")
        record = ModelRecord(
            model_id, dataset_version, "CANDIDATE", evaluation=evaluation
        )
        self._models[model_id] = record
        return record

    def approve(self, model_id: str, human_actor: str) -> ModelRecord:
        """Record explicit human approval."""
        record = self._get(model_id)
        if not human_actor.strip():
            raise ValueError("human approval actor is required")
        if record.status != "CANDIDATE":
            raise ValueError("only candidate models can be approved")
        updated = ModelRecord(
            model_id,
            record.dataset_version,
            "APPROVED",
            human_actor,
            record.evaluation,
        )
        self._models[model_id] = updated
        return updated

    def promote_staging(self, model_id: str) -> ModelRecord:
        """Promote only an approved model to staging."""
        record = self._get(model_id)
        if record.status != "APPROVED":
            raise ValueError("only human-approved models can enter staging")
        if self._staging_model_id is not None:
            previous = self._get(self._staging_model_id)
            self._models[previous.model_id] = ModelRecord(
                previous.model_id,
                previous.dataset_version,
                "APPROVED",
                previous.approved_by,
                previous.evaluation,
            )
        updated = ModelRecord(
            model_id,
            record.dataset_version,
            "STAGING",
            record.approved_by,
            record.evaluation,
        )
        self._models[model_id] = updated
        self._staging_model_id = model_id
        return updated

    def rollback(self, model_id: str) -> ModelRecord:
        """Remove a staging model from service without deleting its record."""
        record = self._get(model_id)
        if record.status != "STAGING":
            raise ValueError("only the staging model can be rolled back")
        updated = ModelRecord(
            model_id,
            record.dataset_version,
            "ROLLED_BACK",
            record.approved_by,
            record.evaluation,
        )
        self._models[model_id] = updated
        self._staging_model_id = None
        return updated

    def _get(self, model_id: str) -> ModelRecord:
        try:
            return self._models[model_id]
        except KeyError as exc:
            raise KeyError(f"model not found: {model_id}") from exc
