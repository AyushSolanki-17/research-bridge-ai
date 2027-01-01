import pytest
from work import Work


@pytest.fixture
def work(client) -> Work:
    return Work(client)


def test_missing_parts_return_at_least_and_missing_is_never_zero(work, client):
    ticket = work.add("Measure me")
    empty = client.get(f"/api/tickets/{ticket['id']}/usage").json()
    assert empty["summary"]["minutes"] is None
    assert empty["summary"]["tokens_in"] is None
    assert empty["summary"]["is_complete"] is False
    assert empty["summary"]["label"] == "nothing reported"

    # Huge costs that would overflow float sums are rejected cleanly with 422.
    huge = client.post(
        f"/api/tickets/{ticket['id']}/usage",
        json={"billing_kind": "own_key", "cost_amount": 1e308, "cost_currency": "USD"},
    )
    assert huge.status_code == 422

    client.post(
        f"/api/tickets/{ticket['id']}/usage",
        json={"agent_name": "Alpha", "agent_model": "M1", "minutes": 12.5},
    )
    partial = client.get(f"/api/tickets/{ticket['id']}/usage").json()["summary"]
    assert partial["minutes"] == 12.5
    assert partial["tokens_in"] is None
    assert partial["tokens_out"] is None
    assert partial["is_complete"] is False
    assert partial["label"] == "at least"


def test_two_currencies_two_agents_and_subscription_never_turns_into_money(work, client):
    ticket = work.add("Dual agent")
    client.post(
        f"/api/tickets/{ticket['id']}/usage",
        json={
            "agent_name": "Alpha",
            "agent_model": "M1",
            "billing_kind": "own_key",
            "minutes": 10,
            "tokens_in": 1000,
            "tokens_out": 200,
            "cost_amount": 0.5,
            "cost_currency": "usd",
        },
    )
    client.post(
        f"/api/tickets/{ticket['id']}/usage",
        json={
            "agent_name": "Beta",
            "agent_model": "M2",
            "billing_kind": "own_key",
            "minutes": 20,
            "tokens_in": 2000,
            "tokens_out": 400,
            "cost_amount": 0.8,
            "cost_currency": "EUR",
        },
    )
    sub = client.post(
        f"/api/tickets/{ticket['id']}/usage",
        json={
            "agent_name": "Gamma",
            "agent_model": "M3",
            "billing_kind": "subscription",
            "minutes": 5,
            "tokens_in": 500,
            "tokens_out": 100,
            "cost_amount": 99.0,
            "cost_currency": "USD",
        },
    ).json()
    assert sub["cost_amount"] is None
    assert sub["cost_currency"] is None

    summary = client.get(f"/api/tickets/{ticket['id']}/usage").json()["summary"]
    assert summary["is_complete"] is True
    assert summary["label"] == ""
    assert summary["minutes"] == 35
    assert summary["tokens_in"] == 3500
    assert summary["tokens_out"] == 700
    assert summary["costs_by_currency"] == {"EUR": 0.8, "USD": 0.5}
    assert summary["subscription_reports"] == 1
    assert summary["own_key_reports"] == 2

    by_agent = client.get(f"{work.path}/usage?by=agent").json()
    assert [g["group"] for g in by_agent["groups"]] == ["Alpha", "Beta", "Gamma"]
    by_model = client.get(f"{work.path}/usage?by=model").json()
    assert [g["group"] for g in by_model["groups"]] == ["M1", "M2", "M3"]


def test_another_organization_cannot_read_or_record_usage(work, client, stranger):
    ticket = work.add("Private")
    assert stranger.get(f"/api/tickets/{ticket['id']}/usage").status_code == 404
    assert (
        stranger.post(f"/api/tickets/{ticket['id']}/usage", json={"minutes": 1}).status_code == 404
    )
    assert stranger.get(f"{work.path}/usage").status_code == 404
