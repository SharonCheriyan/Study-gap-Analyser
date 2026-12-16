from app.services.questions.validator import validate_generated_question

SOURCE_CORPUS = (
    "Chain Rule and Backpropagation. The chain rule states that the derivative of a "
    "composite function f(g(x)) is f'(g(x)) * g'(x). Backpropagation applies the chain rule "
    "to compute gradients of the loss function with respect to neural network weights."
)


def test_valid_mcq_numerical_and_descriptive_pass_validation() -> None:
    mcq = validate_generated_question(
        question_type="mcq",
        prompt_text="Which calculus rule allows backpropagation to compute gradients across composite layers?",
        options=["Chain Rule", "Simpson's Rule", "Bayes' Theorem", "Pigeonhole Principle"],
        correct_answer={"value": "Chain Rule"},
        numeric_tolerance=None,
        explanation="Backpropagation repeatedly applies the chain rule across layers.",
        rubric={},
        concept_name="Chain Rule",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=[],
    )
    assert mcq.status == "passed"
    assert mcq.grounded_in_source is True
    assert mcq.answer_key_verified is True

    num = validate_generated_question(
        question_type="numerical",
        prompt_text="Using the chain rule on f(g(x)) where f'(g(2))=3 and g'(2)=4, what is the derivative at x=2?",
        options=[],
        correct_answer={"value": 12.0},
        numeric_tolerance=0.01,
        explanation="Multiply f'(g(2)) * g'(2) = 3 * 4 = 12.",
        rubric={},
        concept_name="Chain Rule",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=[],
    )
    assert num.status == "passed"

    desc = validate_generated_question(
        question_type="short_answer",
        prompt_text="Explain how backpropagation uses the chain rule to compute weight gradients.",
        options=[],
        correct_answer={"value": "It multiplies local layer derivatives backward from the loss."},
        numeric_tolerance=None,
        explanation="Chain rule decomposes composite layer derivatives.",
        rubric={"criteria": [{"criterion": "Mentions backward gradient product", "points": 2.0}]},
        concept_name="Backpropagation",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=[],
    )
    assert desc.status == "passed"


def test_validator_rejects_bad_answer_key_ambiguity_ungrounded_and_duplicates() -> None:
    bad_key = validate_generated_question(
        question_type="mcq",
        prompt_text="Which rule computes composite derivatives in the chain rule?",
        options=["Product Rule", "Quotient Rule"],
        correct_answer={"value": "Chain Rule"},
        numeric_tolerance=None,
        explanation="Chain rule applies to f(g(x)).",
        rubric={},
        concept_name="Chain Rule",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=[],
    )
    assert bad_key.status == "failed"
    assert bad_key.answer_key_verified is False

    ambiguous = validate_generated_question(
        question_type="mcq",
        prompt_text="Which statement about the chain rule is true?",
        options=["Applies to f(g(x))", "Used in backpropagation", "All of the above", "None"],
        correct_answer={"value": "All of the above"},
        numeric_tolerance=None,
        explanation="All apply.",
        rubric={},
        concept_name="Chain Rule",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=[],
    )
    assert ambiguous.status == "failed"
    assert ambiguous.ambiguity_score >= 0.5

    off_syllabus = validate_generated_question(
        question_type="true_false",
        prompt_text="Jupiter has more than seventy moons orbiting the gas giant.",
        options=[],
        correct_answer={"value": True},
        numeric_tolerance=None,
        explanation="Astronomical observation of Jupiter.",
        rubric={},
        concept_name="Planetary Astronomy",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=[],
    )
    assert off_syllabus.status == "failed"
    assert off_syllabus.grounded_in_source is False

    existing = [
        "Which calculus rule allows backpropagation to compute gradients across composite layers?"
    ]
    duplicate = validate_generated_question(
        question_type="mcq",
        prompt_text="Which calculus rule allows backpropagation to compute gradients across composite layers?",
        options=["Chain Rule", "Bayes Theorem"],
        correct_answer={"value": "Chain Rule"},
        numeric_tolerance=None,
        explanation="Uses the chain rule.",
        rubric={},
        concept_name="Chain Rule",
        source_corpus=SOURCE_CORPUS,
        existing_prompts=existing,
    )
    assert duplicate.status == "failed"
    assert duplicate.duplicate_similarity >= 0.82
