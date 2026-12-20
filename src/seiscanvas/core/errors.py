"""Domain errors for the Stage 1 scientific/data engine."""

from __future__ import annotations


class SeisCanvasError(ValueError):
    """A user-actionable data or scientific-processing error."""

    code = "seiscanvas_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnitError(SeisCanvasError):
    code = "unit_error"


class TopologyError(SeisCanvasError):
    code = "topology_error"


class SamplingError(SeisCanvasError):
    code = "sampling_error"


class MaskError(SeisCanvasError):
    code = "mask_error"


class ReferenceError(SeisCanvasError):
    code = "reference_error"


class SectionError(SeisCanvasError):
    code = "section_error"


class DataValidationError(SeisCanvasError):
    code = "data_validation_error"
