from django.forms.models import model_to_dict

from .intelligence import evaluate
from .models import History


def report(t, v, matches):
    review = evaluate(t, v)
    refs = []
    for record in t.evidence_set.filter(revision=t.revision):
        for claim in record.findings:
            refs.append(
                f"{claim['kind']} · {record.digest[:12]} · {claim['locator']} · {claim['quote']}"
            )
    sections = {
        "Executive summary": f"{t.title} · {t.status} · {review['outcome']}",
        "Tender overview": f"{t.reference} · {t.city} · {t.category} · Revision {t.revision}",
        "Procuring department": t.department,
        "Required products": t.requirements,
        "Product compatibility": "\n".join(
            f"{p.name} · {score}/100 · stock {p.stock}" for score, p in matches
        ),
        "Technical specifications": "\n".join(
            x for x in refs if x.startswith("specification")
        ),
        "Mandatory eligibility": "\n".join(review["reasons"]),
        "Required documentation": ", ".join(
            x for x, flag in [("NTN", t.requires_ntn), ("GST", t.requires_gst)] if flag
        ),
        "Missing evidence": "\n".join(
            x for x in review["reasons"] if "required" in x or "missing" in x
        ),
        "Financial requirements": f"Minimum turnover PKR {t.minimum_turnover}"
        if t.minimum_turnover
        else "",
        "Bid security": f"PKR {t.security}" if t.security else "",
        "Performance security": "\n".join(
            x
            for x in refs
            if x.startswith("security") and "performance" in x.casefold()
        ),
        "Payment conditions": "\n".join(x for x in refs if x.startswith("payment")),
        "Delivery requirements": "\n".join(x for x in refs if x.startswith("delivery")),
        "Risk assessment": "Validate capacity, exact deadline time, tax, security and current amendments before committing.",
        "Closing date": str(t.deadline),
        "Bid recommendation": review["outcome"],
    }
    return History.objects.create(
        vendor=v,
        kind="Report",
        target=t.pk,
        payload={
            "revision": t.revision,
            "sections": sections,
            "source": t.source,
            "reference": t.reference,
            "evidence": refs,
        },
    )


def approval_digest(b):
    import hashlib
    import json

    data = model_to_dict(b, exclude=["approved", "stage", "receipt", "fingerprint"])
    data["company"] = b.vendor.name
    data["notice"] = model_to_dict(b.tender)
    return hashlib.sha256(
        json.dumps(data, default=str, sort_keys=True).encode()
    ).hexdigest()
