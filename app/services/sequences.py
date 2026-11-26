from datetime import date


def get_financial_year(ref_date: date | None = None) -> str:
    """Return Indian Financial Year string (Apr-Mar), e.g., '2026-27'."""
    dt = ref_date or date.today()
    start_year = dt.year if dt.month >= 4 else dt.year - 1
    end_short = str(start_year + 1)[-2:]
    return f"{start_year}-{end_short}"


def next_doc_number(model_cls, field_name: str, prefix: str, ref_date: date | None = None) -> str:
    """Generate sequential FY-scoped document numbers like INV/2026-27/0001."""
    fy = get_financial_year(ref_date)
    like_prefix = f"{prefix}/{fy}/"
    col = getattr(model_cls, field_name)
    existing_vals = (
        model_cls.query.with_entities(col).filter(col.like(f"{like_prefix}%")).all()
    )
    max_seq = 0
    for (val,) in existing_vals:
        try:
            num = int(str(val).rsplit("/", 1)[-1])
            if num > max_seq:
                max_seq = num
        except (ValueError, IndexError):
            continue
    return f"{like_prefix}{max_seq + 1:04d}"
