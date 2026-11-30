import json


def sse(kind, data, event_id=None):
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return prefix + f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
