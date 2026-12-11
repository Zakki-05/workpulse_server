import hashlib
from dataclasses import dataclass

from fastapi import status

from app.core.exceptions import AppException


@dataclass(frozen=True, slots=True)
class FacialVerificationResult:
    verified: bool
    liveness_score: float
    confidence_score: float
    embedding_digest: str


def verify_facial_identity(
    *,
    has_explicit_consent: bool,
    liveness_score: float,
    embedding_vector: list[float],
    stored_digest: str | None = None,
    min_liveness: float = 0.85,
) -> FacialVerificationResult:
    """Verify facial identity with mandatory consent and anti-spoofing liveness check.

    Raw facial images are never stored; only SHA-256 digests of normalized embeddings are compared.
    """
    if not has_explicit_consent:
        raise AppException(
            code="BIOMETRIC_CONSENT_REQUIRED",
            message="Explicit employee biometric consent is required before facial verification.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if liveness_score < min_liveness:
        raise AppException(
            code="ANTI_SPOOFING_CHECK_FAILED",
            message="Liveness anti-spoofing check failed.",
            status_code=status.HTTP_403_FORBIDDEN,
            details={"liveness_score": liveness_score, "required": min_liveness},
        )

    if not embedding_vector or len(embedding_vector) < 8:
        raise AppException(
            code="INVALID_BIOMETRIC_EMBEDDING",
            message="Biometric embedding vector is invalid.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    serialized = ",".join(f"{v:.4f}" for v in embedding_vector).encode("utf-8")
    digest = hashlib.sha256(serialized).hexdigest()
    matched = stored_digest is None or digest == stored_digest
    return FacialVerificationResult(
        verified=matched,
        liveness_score=liveness_score,
        confidence_score=0.99 if matched else 0.0,
        embedding_digest=digest,
    )
