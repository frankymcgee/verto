"""Score recorded responses, not the completion of scheduled checks."""

RATINGS = {"yes": 1, "yes (fixed on the spot)": 0.75, "no": 0}


def set_observation_score(doc, fieldnames):
    ratings = [
        RATINGS[answer]
        for name in fieldnames
        if (answer := str(doc.get(name) or "").strip().casefold()) in RATINGS
    ]
    count = len(ratings)
    doc.set("compliance_answer_count", count)
    percentage = round(100 * sum(ratings) / count, 2) if count else None
    doc.set("compliance_percentage", percentage)
    doc.set("observed_score_label", f"{percentage:g}%" if count else "Not scored")
