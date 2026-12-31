"""The feed says which score is current and why another is not (score_meta in the jobs API)."""
from backend.models.db import Job, Resume


def test_the_feed_names_the_changed_resume(api_client, test_db, monkeypatch):
    import asyncio

    import backend.analyzer.cv_scorer as sc

    r = Resume(name="Ops", is_base=True, json_data={"summary": "Runs Linux servers", "skills": {"OS": "Linux"}})
    j = Job(external_id="e1", company="Acme", title="Engineer", description="Needs Linux. " * 20, status="new")
    test_db.add_all([r, j])
    test_db.commit()
    rid, jid = str(r.id), str(j.id)

    async def reply(prompt, system, max_tokens=0, cached_prefix=None, **kw):
        return {"text": '{"scores": {"Ops": 70}, "best_cv": "Ops"}', "usage": {}, "provider": "p", "model": "m"}
    monkeypatch.setattr(sc, "call_llm", reply)
    asyncio.run(sc.score_single_job(jid, [rid], "light"))

    row = next(x for x in api_client.get("/api/jobs").json()["jobs"] if x["id"] == jid)
    assert row["score_state"] == "scored"
    assert row["score_meta"]["Ops"]["stale"] == [] and row["score_meta"]["Ops"]["depth"] == "light"

    api_client.patch(f"/api/resumes/{rid}", json={"json_data": {"summary": "Runs Windows servers"}})
    for body in (next(x for x in api_client.get("/api/jobs").json()["jobs"] if x["id"] == jid),
                 api_client.get(f"/api/jobs/{jid}").json()):
        assert body["score_state"] == "stale"
        assert body["score_meta"]["Ops"]["stale"] == ["resume_changed"]
        assert body["cv_scores"] == {"Ops": 70}     # kept, and not scored again on its own
    brief = api_client.get("/api/jobs?brief=1").json()["jobs"][0]
    assert "score_meta" not in brief and brief["score_state"] == "stale"
