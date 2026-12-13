def page_reference(source: dict, unknown: str = "页码未记录") -> str:
    page = source.get("page")
    if not page:
        return unknown
    end = source.get("page_end")
    label = f"{page}–{end}" if end and end > page else str(page)
    return f"第 {label} 页"
