from dataclasses import dataclass


@dataclass
class FieldValue:
    value: str
    confidence: str  # "high" | "low" | "not_found"
    page: int = 0
    corrected: bool = False


@dataclass
class MultiCodeField:
    code: str
    value: str
    confidence: str
    page: int = 0
    corrected: bool = False


@dataclass
class ExtractionResult:
    source_file: str
    partner_name: str
    partner_ein: str
    partnership_name: str
    partnership_ein: str
    tax_year: str
    vendor: str
    pages_used: list
    fields: dict
    warnings: list
    errors: list
    calibrated: bool = True  # False when no config/bounds_YYYY.json exists
