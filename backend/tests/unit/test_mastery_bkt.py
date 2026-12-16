from app.services.mastery.estimator import (
    ObservationSample,
    bkt_step,
    compute_bkt_params,
    compute_rule_based_mastery,
)


def test_rule_based_mastery_prevents_single_answer_overconfidence() -> None:
    single = [
        ObservationSample(
            score=1.0,
            is_correct=True,
            difficulty=1,
            bloom_level=1,
            question_type="mcq",
        )
    ]
    score_one, weight_one = compute_rule_based_mastery(single)
    assert weight_one < 3.5
    assert score_one < 0.70  # 1 easy answer never claims full mastery

    consistent = [
        ObservationSample(score=1.0, is_correct=True, difficulty=3, bloom_level=3, question_type="short_answer"),
        ObservationSample(score=1.0, is_correct=True, difficulty=4, bloom_level=4, question_type="short_answer"),
        ObservationSample(score=1.0, is_correct=True, difficulty=4, bloom_level=4, question_type="numerical"),
    ]
    score_consistent, _ = compute_rule_based_mastery(consistent)
    assert score_consistent > 0.90


def test_bkt_guess_slip_sensitivity_and_monotonicity() -> None:
    _, p_learn_tf, p_guess_tf, p_slip_tf = compute_bkt_params("true_false", 2)
    _, p_learn_sa, p_guess_sa, p_slip_sa = compute_bkt_params("short_answer", 2)
    assert p_guess_tf > p_guess_sa

    prior = 0.25
    after_tf = bkt_step(prior, 1.0, p_learn_tf, p_guess_tf, p_slip_tf)
    after_sa = bkt_step(prior, 1.0, p_learn_sa, p_guess_sa, p_slip_sa)
    assert after_sa > after_tf > prior

    # Incorrect answer drops mastery estimate relative to correct answer
    after_wrong = bkt_step(0.65, 0.0, p_learn_sa, p_guess_sa, p_slip_sa)
    assert 0.01 <= after_wrong < 0.65
