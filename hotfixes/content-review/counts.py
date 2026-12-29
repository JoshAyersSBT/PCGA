"""Use the review service's authenticated inventory for portal counts."""


def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected status source near ' + old[:70])
    return text.replace(old, new, 1)


def service(text):
    if 'parsed.query == "summary=1"' in text:
        return text
    return swap(text, '            items = [review_item_payload(item) for item in scan_items(self.root)]',
                '''            inventory = scan_items(self.root)
            if parsed.query == "summary=1":
                counts = {}
                for entry in inventory:
                    counts[entry.source] = counts.get(entry.source, 0) + 1
                self.send_json({"ok": True, "count": len(inventory), "sources": counts})
                return
            items = [review_item_payload(item) for item in inventory]''')


def status(text):
    if 'def review_queue_counts()' in text:
        return text
    text = swap(text,'def build_status() -> dict:', '''def review_queue_counts():
    code, reply = review_api("/api/items?summary=1")
    sources = reply.get("sources")
    total = reply.get("count")
    if (code != 200 or reply.get("ok") is not True or type(total) is not int
            or not isinstance(sources, dict)
            or not all(type(n) is int and n >= 0 for n in sources.values())
            or sum(sources.values()) != total):
        return {"review_items": None, "metadata_pending_items": None,
                "manual_unidentified_items": None, "duplicate_items": None}
    return {"review_items": total, "metadata_pending_items": sources.get("metadata-pending", 0),
            "manual_unidentified_items": sources.get("quarantine", 0),
            "duplicate_items": sources.get("duplicates", 0)}


def build_status() -> dict:''')
    text = swap(text, '"metadata_pending_items": count_top_level(PENDING),', '**review_queue_counts(),')
    text = swap(text, '        "manual_unidentified_items": count_top_level(QUAR_UNIDENTIFIED),', '')
    text = swap(text, 'elif queues["metadata_pending_items"] or queues["manual_unidentified_items"]:',
                'elif queues["review_items"] is None:\n        overall = "review-unavailable"\n    elif queues["review_items"]:')
    start = text.index('def review_api(')
    end = text.index('\ndef ', start+5)
    return text[:start] + swap(text[start:end], 'timeout=15', 'timeout=3 if path == "/api/items?summary=1" else 15') + text[end:]


def ui(html):
    if "Review unavailable" in html and 'd.queues?.review_items' in html:
        return html
    for name in ('d','latestStatus'):
        html = swap(html, f'({name}.queues?.metadata_pending_items||0)+({name}.queues?.manual_unidentified_items||0)',
                    name + (".queues?.review_items??null" if name=='d' else ".queues?.review_items??'Unavailable'"))
    html = swap(html, "||review>0||d.overall==='review-pending'", "||review===null||review>0")
    return swap(html, "review?`${review} review item", "review===null?'Review unavailable':review?`${review} review item")
