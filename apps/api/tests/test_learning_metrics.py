import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_learning_catalog import add_sense, create_book
from test_learning_groups import TARGETS, accept, new_group, snapshot
from test_link_practice import start
from test_link_review import submit

from ownwords.learning_metrics import PilotRow, learning_counts, pilot_summary
from ownwords.models import LearningGroupItem


def test_no_sensitive_fields_and_use_once_per_new_scene(app, learner):
    settings = app.state.settings
    settings.stt_base_url = "https://test.invalid/v1"
    settings.stt_api_key = SecretStr("testing")
    settings.stt_model = "test"

    def report():
        with app.state.session_factory() as db:
            return learning_counts(db)

    assert report()["group_confirmation_rate"] is None
    b = create_book(learner, "私密词书", TARGETS)
    g = new_group(learner, bank_id=b["id"], scene="工作")
    assert report()["group_confirmation_rate"] == 0
    g = accept(learner, g, practice=True)
    assert report()["confirmed"] == 1 and report()["spoken"] == 0
    p = start(learner, g["current"])
    submit(app, learner, p, "Push back.")
    assert snapshot(learner, g)["spoken"] == 1
    add_sense(learner, "push back", "推迟", "旅游 / 行程", "推迟出发")
    add_sense(learner, "push back", "推迟", "旅游 / 行程", "推迟返回")
    assert report() == dict(
        started=1,
        groups_with_confirmation=1,
        group_confirmation_rate=1,
        confirmed=1,
        spoken=1,
        first_practice_rate=1,
        scene_extensions=1,
    )


def test_later_practice_does_not_rewrite_group_completion(app, learner):
    settings = app.state.settings
    settings.stt_base_url = "https://test.invalid/v1"
    settings.stt_api_key = SecretStr("testing")
    settings.stt_model = "test"
    b = create_book(learner, "短语", TARGETS[:1])
    g = accept(learner, new_group(learner, bank_id=b["id"]), practice=False)
    assert g["status"] == "completed" and g["spoken"] == 0
    with app.state.session_factory() as db:
        item = db.scalar(select(LearningGroupItem).filter_by(group_id=g["id"]))
        target = dict(link_id=item.link_id, example_id=item.example_id)
    submit(app, learner, start(learner, target, "guided"), "Push back.")
    assert snapshot(learner, g)["spoken"] == 0
    with app.state.session_factory() as db:
        assert learning_counts(db)["spoken"] == 1


def test_rehearsal_weights_each_participant_and_keeps_non_returners_in_denominator():
    assert pilot_summary([])["day7_rate"] is None
    data = pilot_summary(
        [
            PilotRow(1, True, passed=1),
            PilotRow(3, True, passed=1, technical_failures=1, missing_questions=1),
            PilotRow(2, False, withdrew=True),
        ]
    )
    assert data["day7_rate"] == pytest.approx((1 + 1 / 3) / 3)
    assert (
        data["returned"] == 2
        and data["technical_failures"] == data["withdrawals"] == data["missing_questions"] == 1
    )
    for values in [(0, True), (4, True), (1, False, 1), (1, True, 1, 1)]:
        with pytest.raises(ValueError):
            PilotRow(*values)
