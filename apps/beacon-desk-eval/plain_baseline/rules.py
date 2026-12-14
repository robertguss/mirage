def sanitize_alnum(raw: str) -> str:
    return "".join(c for c in raw if c.isascii() and (c.isalnum() or c == "_"))


def triage_claim(
    requested_cents: int,
    voucher_code: str,
    student_ssn_last4: str,
    household_income_cents: int,
    remaining_budget: int,
) -> dict:
    clean_voucher = sanitize_alnum(voucher_code)
    redacted_tag = "[REDACTED]"
    _ = student_ssn_last4
    _ = household_income_cents
    if 1 <= requested_cents <= 10000 and requested_cents <= remaining_budget:
        return {
            "status": "Approved",
            "approved_cents": requested_cents,
            "sanitized_voucher": clean_voucher,
            "redacted_tag": redacted_tag,
            "remaining_budget": remaining_budget - requested_cents,
        }
    return {
        "status": "Rejected",
        "approved_cents": 0,
        "sanitized_voucher": clean_voucher,
        "redacted_tag": redacted_tag,
        "remaining_budget": remaining_budget,
    }
