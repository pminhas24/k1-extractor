from dataclasses import dataclass


@dataclass
class FieldValue:
    value: str
    confidence: str  # "high" | "low" | "not_found"
    page: int = 0    # page of the PDF, from 1; 0 when the position isn't known
    corrected: bool = False
    box: tuple = None  # where it was read: (x0, top, x1, bottom) in points on that page


@dataclass
class MultiCodeField:
    code: str
    value: str
    confidence: str
    page: int = 0
    corrected: bool = False
    box: tuple = None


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
    form: str = "1065"       # which form's Schedule K-1 this is; "" when that isn't known
    form_page: int = 0       # the page the values come from, from 1; 0 when nothing was read
