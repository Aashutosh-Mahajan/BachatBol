"""Shop suggestions with a fake Sarvam. Real similarity scores need a real key."""
import json

import httpx
import pytest

from agents.sarvam import InMemorySpendCapStore, SarvamClient, SarvamConfig, SarvamError
from agents.shops import OPTIONS, may_send, suggest_categories

VECTORS = {"Raju Corner Stall": [1.0, 0.0], "Raju Corner": [0.96, 0.28], "Metro Cabs": [0.0, 1.0], "Sri Balaji": [-1.0, 0.0]}


def client(calls, choice=None, down=()):
    def handle(request):
        body = json.loads(request.content)
        calls.append((request.url.path, body))
        if request.url.path in down:
            return httpx.Response(400, json={})
        if request.url.path == "/v2/embeddings":
            rows = [{"index": i, "embedding": VECTORS[t.split("text: ")[1]]} for i, t in enumerate(body["input"])]
            return httpx.Response(200, json={"data": rows[::-1]})
        answers = {
            q: {"probabilities": {**dict.fromkeys(OPTIONS, 0.0), **(choice or {})}} for q in body["questions"]
        }
        return httpx.Response(200, json={"answers": answers})

    config = SarvamConfig(api_key="test-only", base_url="https://fake.test", max_retries=0)
    return SarvamClient(config, spend_cap=InMemorySpendCapStore(100), transport=httpx.MockTransport(handle))


KNOWN = {"Raju Corner": "food", "Metro Cabs": "travel"}


def test_a_similar_shop_wins_and_only_the_rest_goes_to_prism():
    calls = []
    found = suggest_categories(client(calls, {"health": 0.9}), ["Raju Corner Stall", "Sri Balaji"], KNOWN)
    assert found == [("Raju Corner Stall", "food", "Raju Corner"), ("Sri Balaji", "health", None)]
    assert [path for path, _ in calls] == ["/v2/embeddings", "/v2/systemone"]
    assert "Raju" not in calls[1][1]["state"] and len(calls[1][1]["questions"]) == 1


@pytest.mark.parametrize("scores", [{"cannot_tell": 0.95}, {"food": 0.6, "travel": 0.4}, {"invented": 1.0}])
def test_an_unclear_shop_gets_no_suggestion(scores):
    assert suggest_categories(client([], scores), ["Sri Balaji"], {}) == []


def test_upi_ids_and_phone_numbers_are_never_sent():
    names = ["rahul@okaxis", "98765 43210", "Shop 9876543210", " "]
    assert not any(map(may_send, names)) and may_send("Cafe 1947")
    calls = []
    assert suggest_categories(client(calls), names, {"someone@upi": "rent"}) == [] and calls == []


def test_one_model_down_leaves_the_other_and_both_down_is_an_error():
    answer = {"health": 0.9}
    assert suggest_categories(client([], answer, ["/v2/embeddings"]), ["Sri Balaji"], KNOWN) == [("Sri Balaji", "health", None)]
    assert suggest_categories(client([], answer, ["/v2/systemone"]), ["Raju Corner Stall"], KNOWN)[0][1] == "food"
    with pytest.raises(SarvamError):
        suggest_categories(client([], answer, ["/v2/embeddings", "/v2/systemone"]), ["Sri Balaji"], KNOWN)


def test_wrong_embeddings_are_refused():
    def handle(_):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": []}]})

    config = SarvamConfig(api_key="test-only", base_url="https://fake.test")
    with pytest.raises(SarvamError):
        SarvamClient(config, spend_cap=InMemorySpendCapStore(100), transport=httpx.MockTransport(handle)).embed(["a"])
