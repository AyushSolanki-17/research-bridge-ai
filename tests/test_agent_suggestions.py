"""Tests for agent research read tools and suggestion workflow."""

from test_agent_queue import _call_json, _create_connection, _queue_ticket, mcp_session
from work import Work


class _FakeOpenAlex:
    """Fake OpenAlex client that counts lookups so we verify deferred DOI lookup."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def paper(self, doi: str) -> dict:
        self.calls.append(doi)
        return {
            "title": "Sample Study",
            "authors": ["A. Author"],
            "year": 2026,
            "venue": "Journal of Tests",
            "licence": "cc-by",
            "source": "openalex",
            "record_id": "W123",
            "fetched_at": "2026-12-22T12:00:00+00:00",
            "retracted": False,
        }


async def test_agent_reads_linked_context_and_suggests_without_modifying(
    app, client, stranger, clock
):
    fake_openalex = _FakeOpenAlex()
    app.state.openalex = fake_openalex
    work, ticket, q, d, linked_paper, other_paper = _seed_research_ticket(client, fake_openalex)
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        _call_json(
            await session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "Researcher", "model": "m1"}
            )
        )
        ctx = _call_json(await session.call_tool("get_research_context", {"task_id": task["id"]}))
        assert [item["id"] for item in ctx["questions"]] == [q["id"]]
        assert "answer" not in ctx["questions"][0]
        assert [item["id"] for item in ctx["decisions"]] == [d["id"]]
        assert [item["id"] for item in ctx["papers"]] == [linked_paper["id"]]
        assert "pdf" not in ctx["papers"][0]

        paper = _call_json(
            await session.call_tool(
                "get_paper", {"task_id": task["id"], "paper_id": linked_paper["id"]}
            )
        )
        assert paper["doi"] == "10.1000/linked"
        assert (
            await session.call_tool(
                "get_paper", {"task_id": task["id"], "paper_id": other_paper["id"]}
            )
        ).is_error
        assert (await session.call_tool("change_decision", {"decision_id": d["id"]})).is_error
        assert (
            await session.call_tool("suggest_paper", {"task_id": task["id"], "doi": "not-a-doi"})
        ).is_error
        suggested = await _make_suggestions(session, task["id"])
        assert fake_openalex.calls == []

    _verify_accept_refuse_and_isolation(client, stranger, work, fake_openalex, suggested)


def _seed_research_ticket(client, fake_openalex):
    work = Work(client, kind="both")
    q = client.post(f"{work.path}/questions", json={"text": "Why does it converge?"}).json()
    d = client.post(f"{work.path}/decisions", json={"text": "Use Adam", "reason": "Stable"}).json()
    linked_paper = client.post(f"{work.path}/papers", json={"doi": "10.1000/linked"}).json()
    other_paper = client.post(f"{work.path}/papers", json={"doi": "10.1000/other"}).json()
    fake_openalex.calls.clear()
    ticket = work.add(title="Check convergence", side="research")
    for kind, rec_id in (
        ("question", q["id"]),
        ("decision", d["id"]),
        ("paper", linked_paper["id"]),
    ):
        res = client.post(
            f"{work.path}/links",
            json={
                "from_kind": kind,
                "from_id": rec_id,
                "to_kind": "ticket",
                "to_id": ticket["id"],
            },
        )
        assert res.status_code == 201, res.text
    return work, ticket, q, d, linked_paper, other_paper


async def _make_suggestions(session, task_id: str) -> tuple[dict, dict, dict, dict]:
    sq = _call_json(
        await session.call_tool(
            "suggest_question",
            {"task_id": task_id, "text": "Does LR decay help?", "reason": "Seen in logs"},
        )
    )
    sd = _call_json(
        await session.call_tool(
            "suggest_decision",
            {"task_id": task_id, "text": "Warmup 100 steps", "reason": "Avoids spikes"},
        )
    )
    sp = _call_json(
        await session.call_tool(
            "suggest_paper",
            {"task_id": task_id, "doi": "10.1000/newpaper", "reason": "Related work"},
        )
    )
    sc = _call_json(
        await session.call_tool(
            "suggest_claim", {"task_id": task_id, "text": "Warmup reduces variance"}
        )
    )
    return sq, sd, sp, sc


def _verify_accept_refuse_and_isolation(client, stranger, work, fake_openalex, suggested):
    sq, sd, sp, sc = suggested
    listed = client.get(f"{work.path}/suggestions", params={"state": "pending"}).json()
    assert len(listed) == 4
    accepted_q = client.post(
        f"/api/suggestions/{sq['id']}/accept", json={"text": "Does cosine LR decay help?"}
    )
    assert accepted_q.status_code == 200
    assert accepted_q.json()["created_record_id"]
    assert client.post(f"/api/suggestions/{sd['id']}/accept", json={}).status_code == 200
    assert client.post(f"/api/suggestions/{sp['id']}/accept", json={}).status_code == 200
    assert fake_openalex.calls == ["10.1000/newpaper"]
    refused_c = client.post(
        f"/api/suggestions/{sc['id']}/refuse", json={"reason": "Not proven yet"}
    )
    assert refused_c.status_code == 200
    assert refused_c.json()["state"] == "refused"
    assert stranger.get(f"{work.path}/suggestions").status_code == 404
    assert stranger.post(f"/api/suggestions/{sq['id']}/accept", json={}).status_code == 404
    assert (
        stranger.post(f"/api/suggestions/{sc['id']}/refuse", json={"reason": "nope"}).status_code
        == 404
    )


async def test_engineering_project_refuses_research_tools(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Eng only task")
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        for tool, args in (
            ("get_research_context", {"task_id": task["id"]}),
            ("get_paper", {"task_id": task["id"], "paper_id": "any"}),
            ("suggest_question", {"task_id": task["id"], "text": "Q?"}),
            ("suggest_decision", {"task_id": task["id"], "text": "D"}),
            ("suggest_paper", {"task_id": task["id"], "doi": "10.1000/xyz"}),
            ("suggest_claim", {"task_id": task["id"], "text": "C"}),
        ):
            res = await session.call_tool(tool, args)
            assert res.is_error
            assert "research" in res.content[0].text.lower()
