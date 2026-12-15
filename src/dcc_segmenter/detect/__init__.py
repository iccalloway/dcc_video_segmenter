"""Layer 3: features -> evidence. A detector reports what it saw; it never
assigns ends or stone numbers. See docs/architecture.md."""
from .base import Detector, run

__all__ = ["Detector", "run"]
