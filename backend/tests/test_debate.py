"""Speak & debate, in practice mode (the tests run with every AI key blanked)."""
from app.services import debate


def said(text):
    return {"who": "student", "text": text, "point_id": None}


def test_topics_are_complete():
    for item in debate.topics():
        topic = debate.topic_for(item["id"], "")
        assert len({p["id"] for p in topic["points"]}) == len(topic["points"])
        assert all(p["any"] and p["ask"] and p["explain"] for p in topic["points"])
        assert len(topic["pushbacks"]) >= 2


def test_matching_needs_every_word_at_the_start_of_a_word():
    point = {"any": [["equal", "opposite"]]}
    assert debate.mentions(point, "They are EQUAL, and opposite!")
    assert not debate.mentions(point, "They are equal")
    assert not debate.mentions(point, "unequal and opposite")


def test_hindi_words_are_matched():
    topic = debate.topic_for("seasons", "")
    assert debate.coverage(topic, [said("पृथ्वी की धुरी झुकी हुई है")]) == ["tilt"]


def test_challenges_the_missing_idea_and_concedes_when_answered():
    topic = debate.topic_for("seasons", "")
    turns = [said("We have seasons because the earth is tilted and it goes around the sun")]
    first = debate.practice_turn(topic, turns)
    assert first["point_id"] == "angle" and not first["done"]
    turns += [{"who": "bot", "text": first["reply"], "point_id": "angle"}, said("rays fall more directly in summer")]
    second = debate.practice_turn(topic, turns)
    assert "Fair point" in second["reply"] and second["point_id"] == "day-length"


def test_debate_ends_after_the_set_number_of_challenges():
    topic = debate.topic_for("sweating", "")
    turns = [said("no idea")]
    for _ in range(debate.ROUNDS):
        move = debate.practice_turn(topic, turns)
        assert not move["done"]
        turns += [{"who": "bot", "text": move["reply"], "point_id": move["point_id"]}, said("still no idea")]
    assert debate.practice_turn(topic, turns)["done"]


def test_tidy_keeps_the_ideas():
    assert debate.tidy("um so the the earth is uh tilted you know") == "So the earth is tilted."
    assert debate.tidy("i think plants respire. they also photosynthesise") == "I think plants respire. They also photosynthesise."
    assert debate.tidy("  uh  ") == ""


def test_api_needs_no_account(client):
    config = client.get("/api/debate/config").json()
    assert config["ai"] is False and len(config["topics"]) == 6
    body = {"topic_id": "seasons", "turns": [{"who": "student", "text": "the earth is tilted"}]}
    turn = client.post("/api/debate/turn", json=body).json()
    assert turn["mode"] == "practice" and turn["reply"]
    report = client.post("/api/debate/report", json=body).json()
    assert report["score"] == 25 and report["written_answer"] == "The earth is tilted."
    assert client.post("/api/debate/turn", json={"turns": body["turns"]}).status_code == 422


def test_own_question_checks_the_shape_of_the_argument():
    topic = debate.topic_for("own", "Is zero a number?")
    assert debate.coverage(topic, [said("yes because it has a value")]) == ["reason"]
