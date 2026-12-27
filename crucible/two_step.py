"""The two-step grader: a small model on the laptop reads every answer, and only what it flags goes to Gemini.

The small model rarely misses a clear mistake but calls too many right answers wrong. Gemini is better at telling the two
apart. So the small one clears the easy answers for free and Gemini has the last word on the rest.
"""


def grade(case, small, gemini):
    """small and gemini each take a case and return a verdict. "by" says who had the last word."""
    first = small(case)
    if first["verdict"] == "right":
        return {**first, "by": "laptop"}
    return {**gemini(case), "by": "gemini", "laptop": first}  # flagged, or no usable verdict
