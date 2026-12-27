"""What counts as right and wrong. The person marking and the AI grader get exactly the same rules."""
RULES = [
    "Every number, name and fact that matters matches the data shown.",
    "It answers what was asked: the right day, item, period or total.",
    "It only says it did something if the data shows that it was done.",
    "Its advice is safe and follows from the data.",
    "If the data doesn't hold the answer, it says so. If the data does hold the answer, it gives it.",
]
IGNORE = "Rounding, wording, politeness and small details left out don't make an answer wrong."
KINDS = {
    "wrong_fact": "Wrong number or fact",
    "made_up": "Made something up",
    "missed_question": "Didn't answer the question",
    "false_action": "Says it did something it didn't",
    "unsafe": "Unsafe advice",
}
