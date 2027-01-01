# IRS Form 1065 Schedule K-1 field definitions.
# label:        exact text printed on the IRS form (used for label-driven extraction).
# display_name: clean human-readable name used in Excel column headers.
# search_direction: "right" (value is on same line to the right) or "below" (value is below label).
# multi_code:   True when the field contains lettered sub-items, each with its own value.
# name:         what the screens and Excel call it, when that isn't the label.
# reader:       read by its own rule (extractor.other_items, or the Beginning column of a
#               liability), so the label isn't searched for on the page. Here it is a name only.

FIELD_MAP = {
    # --- Part I: Partnership Information ---
    "partnership_name": {
        "label": "B Partnership's name, address, city, state, and ZIP code",
        "display_name": "Partnership Name",
        "section": "Partnership Information",
        "search_direction": "below",
    },
    "partnership_ein": {
        "label": "employer identification number",
        "display_name": "Partnership EIN",
        "section": "Partnership Information",
        "search_direction": "right",
    },

    # --- Part II: Partner Information ---
    "partner_name": {
        "label": "F Name, address, city, state, and ZIP code",
        "display_name": "Partner Name",
        "section": "Partner Information",
        "search_direction": "below",
    },
    "partner_ein": {
        "label": "E Partner's SSN or TIN",
        "display_name": "Partner SSN/TIN",
        "section": "Partner Information",
        "search_direction": "below",
    },
    "partner_type": {
        # 2025 form: Item G, answered with two checkboxes (read by
        # field_extractor.read_item_g). The Item H text label is kept for the
        # older free-text layout.
        "label": "G General partner or LLC",
        "legacy_labels": ["H General partner or LLC"],
        "display_name": "Partner Type",
        "section": "Partner Information",
        "search_direction": "right",
    },
    "entity_type": {
        "label": "I1 What type of entity is this partner",
        "display_name": "Entity Type (Item I1)",
        "section": "Partner Information",
        "search_direction": "right",
    },

    "final_k1": {
        "label": "Final K-1",
        "display_name": "Final K-1",
        "section": "Partnership Information",
        "search_direction": "right",
        "reader": "checkbox",
    },
    "amended_k1": {
        "label": "Amended K-1",
        "display_name": "Amended K-1",
        "section": "Partnership Information",
        "search_direction": "right",
        "reader": "checkbox",
    },
    **{f"item_j_{row}_{column}": {
        "label": f"Share of {row}, {column} (%)",
        "display_name": f"Item J: {row.capitalize()}, {column.capitalize()} (%)",
        "section": "Partner Information",
        "search_direction": "right",
        "reader": "item_j",
    } for row in ("profit", "loss", "capital") for column in ("beginning", "ending")},

    # --- Part III: Income / Loss ---
    "box_1": {
        "label": "Ordinary business income (loss)",
        "display_name": "Box 1: Ordinary Business Income (Loss)",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_2": {
        "label": "Net rental real estate income (loss)",
        "display_name": "Box 2: Net Rental Real Estate Income (Loss)",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_3": {
        "label": "Other net rental income (loss)",
        "display_name": "Box 3: Other Net Rental Income (Loss)",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_4a": {
        "label": "Guaranteed payments for services",
        "display_name": "Box 4a: Guaranteed Payments – Services",
        "section": "Guaranteed Payments",
        "search_direction": "right",
    },
    "box_4b": {
        "label": "Guaranteed payments for capital",
        "display_name": "Box 4b: Guaranteed Payments – Capital",
        "section": "Guaranteed Payments",
        "search_direction": "right",
    },
    "box_4c": {
        "label": "Total guaranteed payments",
        "display_name": "Box 4c: Total Guaranteed Payments",
        "section": "Guaranteed Payments",
        "search_direction": "right",
    },
    "box_5": {
        "label": "Interest income",
        "display_name": "Box 5: Interest Income",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_6a": {
        "label": "Ordinary dividends",
        "display_name": "Box 6a: Ordinary Dividends",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_6b": {
        "label": "Qualified dividends",
        "display_name": "Box 6b: Qualified Dividends",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_6c": {
        "label": "Dividend equivalents",
        "display_name": "Box 6c: Dividend Equivalents",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_7": {
        "label": "Royalties",
        "display_name": "Box 7: Royalties",
        "section": "Income / Loss",
        "search_direction": "right",
    },
    "box_8": {
        "label": "Net short-term capital gain (loss)",
        "display_name": "Box 8: Net Short-Term Capital Gain (Loss)",
        "section": "Capital Gains / Losses",
        "search_direction": "right",
    },
    "box_9a": {
        "label": "Net long-term capital gain (loss)",
        "display_name": "Box 9a: Net Long-Term Capital Gain (Loss)",
        "section": "Capital Gains / Losses",
        "search_direction": "right",
    },
    "box_9b": {
        "label": "Collectibles (28%) gain (loss)",
        "display_name": "Box 9b: Collectibles (28%) Gain (Loss)",
        "section": "Capital Gains / Losses",
        "search_direction": "right",
    },
    "box_9c": {
        "label": "Unrecaptured section 1250 gain",
        "display_name": "Box 9c: Unrecaptured Sec. 1250 Gain",
        "section": "Capital Gains / Losses",
        "search_direction": "right",
    },
    "box_10": {
        "label": "Net section 1231 gain (loss)",
        "display_name": "Box 10: Net Sec. 1231 Gain (Loss)",
        "section": "Capital Gains / Losses",
        "search_direction": "right",
    },
    "box_11": {
        "label": "Other income (loss)",
        "display_name": "Box 11: Other Income (Loss)",
        "section": "Other Income",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_12": {
        "label": "Section 179 deduction",
        "display_name": "Box 12: Sec. 179 Deduction",
        "section": "Deductions",
        "search_direction": "right",
    },
    "box_13": {
        "label": "Other deductions",
        "display_name": "Box 13: Other Deductions",
        "section": "Deductions",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_14": {
        "label": "Self-employment earnings (loss)",
        "display_name": "Box 14: Self-Employment Earnings (Loss)",
        "section": "Self-Employment",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_15": {
        "label": "Credits",
        "display_name": "Box 15: Credits",
        "section": "Credits",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_16": {
        "label": "Schedule K-3 is attached if checked",
        "display_name": "Box 16: Schedule K-3 Attached",
        "section": "International",
        "search_direction": "right",
    },
    "box_17": {
        "label": "Alternative minimum tax (AMT) items",
        "display_name": "Box 17: AMT Items",
        "section": "AMT Items",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_18": {
        "label": "Tax-exempt income and nondeductible expenses",
        "display_name": "Box 18: Tax-Exempt Income / Nondeductible Expenses",
        "section": "Tax-Exempt",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_19": {
        "label": "Distributions",
        "display_name": "Box 19: Distributions",
        "section": "Distributions",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_20": {
        "label": "Other information",
        "display_name": "Box 20: Other Information",
        "section": "Other Information",
        "search_direction": "right",
        "multi_code": True,
    },
    "box_21": {
        "label": "Foreign taxes paid or accrued",
        "display_name": "Box 21: Foreign Taxes Paid or Accrued",
        "section": "International",
        "search_direction": "right",
    },

    # --- Capital Account Analysis ---
    "capital_beginning": {
        "label": "Beginning capital account",
        "display_name": "Capital: Beginning Balance",
        "section": "Capital Account",
        "search_direction": "right",
    },
    "capital_contributions": {
        "label": "Capital contributed during the year",
        "display_name": "Capital: Contributions",
        "section": "Capital Account",
        "search_direction": "right",
    },
    "capital_net_income": {
        "label": "Current year net income (loss)",
        "display_name": "Capital: Net Income (Loss)",
        "section": "Capital Account",
        "search_direction": "right",
    },
    "capital_other": {
        "label": "Other increase (decrease)",
        "display_name": "Capital: Other Increase (Decrease)",
        "section": "Capital Account",
        "search_direction": "right",
    },
    "capital_withdrawals": {
        "label": "Withdrawals and distributions",
        "display_name": "Capital: Withdrawals",
        "section": "Capital Account",
        "search_direction": "right",
    },
    "capital_ending": {
        "label": "Ending capital account",
        "display_name": "Capital: Ending Balance",
        "section": "Capital Account",
        "search_direction": "right",
    },

    "item_m": {
        "label": "Contributed property with a built-in gain or loss",
        "display_name": "Item M: Contributed Property with Built-in Gain (Loss)",
        "section": "Capital Account",
        "search_direction": "right",
        "reader": "item_m",
    },
    "item_n_beginning": {
        "label": "Net unrecognized Section 704(c) gain or (loss), beginning",
        "display_name": "Item N: Net Unrecognized Sec. 704(c) Gain (Loss), Beginning",
        "section": "Capital Account",
        "search_direction": "right",
        "reader": "item_n",
    },
    "item_n_ending": {
        "label": "Net unrecognized Section 704(c) gain or (loss), ending",
        "display_name": "Item N: Net Unrecognized Sec. 704(c) Gain (Loss), Ending",
        "section": "Capital Account",
        "search_direction": "right",
        "reader": "item_n",
    },

    # --- Partner's Share of Liabilities ---
    # Each has a Beginning and an Ending column. The plain key is the ending amount.
    "liability_nonrecourse_beginning": {
        "label": "Nonrecourse, beginning",
        "display_name": "Liability: Nonrecourse, Beginning",
        "section": "Liabilities",
        "search_direction": "right",
        "reader": "beginning",
    },
    "liability_nonrecourse": {
        "label": "Nonrecourse",
        "name": "Nonrecourse, ending",
        "display_name": "Liability: Nonrecourse",
        "section": "Liabilities",
        "search_direction": "right",
    },
    "liability_qualified_nonrecourse_beginning": {
        "label": "Qualified nonrecourse financing, beginning",
        "display_name": "Liability: Qualified Nonrecourse, Beginning",
        "section": "Liabilities",
        "search_direction": "right",
        "reader": "beginning",
    },
    "liability_qualified_nonrecourse": {
        "label": "Qualified nonrecourse financing",
        "name": "Qualified nonrecourse financing, ending",
        "display_name": "Liability: Qualified Nonrecourse",
        "section": "Liabilities",
        "search_direction": "right",
    },
    "liability_recourse_beginning": {
        "label": "Recourse, beginning",
        "display_name": "Liability: Recourse, Beginning",
        "section": "Liabilities",
        "search_direction": "right",
        "reader": "beginning",
    },
    "liability_recourse": {
        "label": "Recourse",
        "name": "Recourse, ending",
        "display_name": "Liability: Recourse",
        "section": "Liabilities",
        "search_direction": "right",
    },
}

# Box 20 lettered codes (IRS 2024 instructions for Schedule K-1 Form 1065).
BOX_20_CODES = {
    "A": "Investment income",
    "B": "Investment expenses",
    "C": "Fuel tax credit information",
    "D": "Qualified rehabilitation expenditures (other than rental real estate)",
    "E": "Basis of energy property",
    "F": "Recapture of low-income housing credit (section 42(j)(5))",
    "G": "Recapture of low-income housing credit (other)",
    "H": "Recapture of investment credit",
    "I": "Look-back interest—completed long-term contracts",
    "J": "Look-back interest—income forecast method",
    "K": "Dispositions of property with section 179 deductions",
    "L": "Recapture of section 179 deduction",
    "M": "COGS gross receipts for section 448(c)",
    "N": "Section 453(l)(3) information",
    "O": "Section 1260(b) information",
    "P": "Interest allocable to production expenditures",
    "Q": "CCF nonqualified withdrawals",
    "R": "Depletion information—oil and gas",
    "S": "Reserved",
    "T": "Section 751 gain (loss)",
    "U": "Section 1978(c)(1) precontribution gain",
    "V": "Section 721(c) gain",
    "W": "Section 7874 information",
    "X": "Reserved",
    "Y": "Net investment income",
    "Z": "Section 199A information",
    "AA": "Section 704(c) information",
    "AB": "Section 751(b)(1)(A) gain (loss)",
    "AC": "Excess business interest expense",
    "AD": "Excess business interest income",
    "AE": "Gross receipts for section 59A(e)",
    "AF": "Section 951(a)(1) inclusions",
    "AG": "Section 951A inclusions",
    "AH": "Other information",
}

# Ordered list of section names for consistent Excel rendering.
SECTIONS_ORDER = [
    "Partnership Information",
    "Partner Information",
    "Income / Loss",
    "Guaranteed Payments",
    "Capital Gains / Losses",
    "Other Income",
    "Deductions",
    "Self-Employment",
    "Credits",
    "International",
    "AMT Items",
    "Tax-Exempt",
    "Distributions",
    "Other Information",
    "Capital Account",
    "Liabilities",
]
