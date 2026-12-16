import math
import re
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ALLOWED_QUESTION_TYPES = {
    "mcq",
    "true_false",
    "fill_blank",
    "short_answer",
    "long_descriptive",
    "numerical",
    "application",
    "problem_solving",
    "coding",
}

AMBIGUOUS_PHRASES = (
    "all of the above",
    "none of the above",
    "both a and b",
    "either a or b",
    "always never",
)


@dataclass
class QuestionValidationResult:
    status: str  # passed | failed
    grounded_in_source: bool
    answer_key_verified: bool
    ambiguity_score: float
    duplicate_similarity: float
    validator_notes: str


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower())}


def _verify_answer_key(
    question_type: str,
    prompt_text: str,
    options: list[str],
    correct_answer: dict,
    numeric_tolerance: float | None,
    rubric: dict,
) -> tuple[bool, list[str]]:
    notes: list[str] = []
    val = correct_answer.get("value")

    if question_type == "mcq":
        cleaned_opts = [o.strip() for o in options if o and o.strip()]
        if len(cleaned_opts) < 2:
            notes.append("MCQ must provide at least 2 distinct options.")
            return False, notes
        if len({o.lower() for o in cleaned_opts}) != len(cleaned_opts):
            notes.append("MCQ contains duplicate options.")
            return False, notes
        if not isinstance(val, str) or val.strip().lower() not in {o.lower() for o in cleaned_opts}:
            notes.append("MCQ correct answer does not match any provided option.")
            return False, notes
        return True, notes

    if question_type == "true_false":
        if isinstance(val, bool):
            return True, notes
        if isinstance(val, str) and val.strip().lower() in ("true", "false"):
            return True, notes
        notes.append("True/False answer key must be 'true' or 'false'.")
        return False, notes

    if question_type == "fill_blank":
        if "___" not in prompt_text and "____" not in prompt_text:
            notes.append("Fill-in-the-blank prompt must include a blank marker (___).")
            return False, notes
        if not isinstance(val, str) or not val.strip():
            notes.append("Fill-in-the-blank requires a non-empty answer string.")
            return False, notes
        return True, notes

    if question_type == "numerical":
        try:
            num = float(val)
        except (TypeError, ValueError):
            notes.append("Numerical question correct answer must be a valid number.")
            return False, notes
        if not math.isfinite(num):
            notes.append("Numerical answer must be finite.")
            return False, notes
        if numeric_tolerance is not None and numeric_tolerance < 0:
            notes.append("Numeric tolerance cannot be negative.")
            return False, notes
        return True, notes

    if question_type in ("short_answer", "long_descriptive", "application", "problem_solving"):
        if not isinstance(val, str) or len(val.strip()) < 5:
            notes.append("Descriptive/problem-solving question requires a reference answer.")
            return False, notes
        criteria = rubric.get("criteria")
        if not isinstance(criteria, list) or len(criteria) == 0:
            notes.append("Descriptive/problem-solving question requires evaluation rubric criteria.")
            return False, notes
        return True, notes

    if question_type == "coding":
        return True, notes

    notes.append(f"Unsupported question type '{question_type}'.")
    return False, notes


def _compute_ambiguity(prompt_text: str, options: list[str], explanation: str) -> tuple[float, list[str]]:
    score = 0.0
    notes: list[str] = []
    lower_prompt = prompt_text.strip().lower()

    if len(prompt_text.strip()) < 15:
        score += 0.6
        notes.append("Prompt is too short and likely ambiguous.")
    if not explanation.strip():
        score += 0.3
        notes.append("Missing explanation for correct answer.")

    combined = f"{lower_prompt} {' '.join(o.lower() for o in options)}"
    for phrase in AMBIGUOUS_PHRASES:
        if phrase in combined:
            score += 0.55
            notes.append(f"Contains ambiguous phrasing: '{phrase}'.")
            break

    return min(1.0, round(score, 3)), notes


def _check_source_grounding(
    prompt_text: str,
    explanation: str,
    concept_name: str,
    source_corpus: str,
) -> tuple[bool, list[str]]:
    if not source_corpus.strip():
        return False, ["Source material corpus is empty."]

    q_text = f"{concept_name} {prompt_text} {explanation}"
    q_tokens = _tokens(q_text)
    src_tokens = _tokens(source_corpus)
    if not q_tokens or not src_tokens:
        return False, ["Insufficient tokens to verify source grounding."]

    overlap_ratio = len(q_tokens & src_tokens) / len(q_tokens)
    concept_tokens = _tokens(concept_name)
    concept_supported = bool(concept_tokens & src_tokens)

    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        mat = vec.fit_transform([q_text.lower(), source_corpus.lower()])
        tfidf_sim = float(cosine_similarity(mat[0:1], mat[1:2])[0][0])
    except ValueError:
        tfidf_sim = 0.0

    grounded = concept_supported and (overlap_ratio >= 0.20 or tfidf_sim >= 0.12)
    if not grounded:
        return (
            False,
            [
                f"Low alignment with uploaded study material (token_overlap={overlap_ratio:.2f}, tfidf={tfidf_sim:.2f})."
            ],
        )
    return True, []


def _check_duplicate_similarity(prompt_text: str, existing_prompts: list[str]) -> float:
    if not existing_prompts:
        return 0.0
    norm_new = re.sub(r"\s+", " ", prompt_text.strip().lower())
    for p in existing_prompts:
        if re.sub(r"\s+", " ", p.strip().lower()) == norm_new:
            return 1.0
    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        mat = vec.fit_transform([norm_new] + [p.lower() for p in existing_prompts])
        sims = cosine_similarity(mat[0:1], mat[1:])[0]
        return round(float(max(sims)), 3)
    except ValueError:
        return 0.0


def validate_generated_question(
    *,
    question_type: str,
    prompt_text: str,
    options: list[str],
    correct_answer: dict,
    numeric_tolerance: float | None,
    explanation: str,
    rubric: dict,
    concept_name: str,
    source_corpus: str,
    existing_prompts: list[str],
) -> QuestionValidationResult:
    """Validate answer key, ambiguity, source grounding, and duplicate similarity."""
    all_notes: list[str] = []

    key_ok, key_notes = _verify_answer_key(
        question_type=question_type,
        prompt_text=prompt_text,
        options=options,
        correct_answer=correct_answer,
        numeric_tolerance=numeric_tolerance,
        rubric=rubric,
    )
    all_notes.extend(key_notes)

    ambiguity_score, amb_notes = _compute_ambiguity(prompt_text, options, explanation)
    all_notes.extend(amb_notes)

    grounded_ok, ground_notes = _check_source_grounding(
        prompt_text=prompt_text,
        explanation=explanation,
        concept_name=concept_name,
        source_corpus=source_corpus,
    )
    all_notes.extend(ground_notes)

    dup_sim = _check_duplicate_similarity(prompt_text, existing_prompts)
    if dup_sim >= 0.82:
        all_notes.append(f"Duplicate question detected (similarity={dup_sim:.2f}).")

    passed = (
        key_ok
        and grounded_ok
        and ambiguity_score < 0.5
        and dup_sim < 0.82
    )
    status = "passed" if passed else "failed"
    if passed and not all_notes:
        all_notes.append("Passed answer-key, grounding, ambiguity, and duplicate validation.")

    return QuestionValidationResult(
        status=status,
        grounded_in_source=grounded_ok,
        answer_key_verified=key_ok,
        ambiguity_score=ambiguity_score,
        duplicate_similarity=dup_sim,
        validator_notes=" | ".join(all_notes),
    )
