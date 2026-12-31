"""Links that a record's own field makes, such as the research question a claim answers.

They are read from the field, never copied into the links table, so the two cannot disagree.
"""

from sqlalchemy import Connection, text

from research_bridge_server.traceability.models import Link, RecordKind

# Each row reads: the record of the first kind is named by the record of the second kind.
# Every query returns the same columns, in this order.
_QUERIES: tuple[str, ...] = (
    "SELECT 'question', question_id, 'hypothesis', id, '', created_at, created_by FROM hypotheses"
    " WHERE organization_id = :org AND project_id = :project",
    "SELECT 'question', question_id, 'decision', id, '', decided_on, decided_by FROM decisions"
    " WHERE organization_id = :org AND project_id = :project AND question_id IS NOT NULL",
    "SELECT 'question', question_id, 'paper', id, '', added_at, '' FROM project_papers"
    " WHERE organization_id = :org AND project_id = :project AND question_id IS NOT NULL",
    "SELECT 'question', question_id, 'claim', id, '', created_at, created_by FROM claims"
    " WHERE organization_id = :org AND project_id = :project AND question_id IS NOT NULL",
    "SELECT 'hypothesis', hypothesis_id, 'experiment', id, '', created_at, created_by"
    " FROM experiments"
    " WHERE organization_id = :org AND project_id = :project AND hypothesis_id IS NOT NULL",
    "SELECT kind, target_id, 'claim', claim_id, meaning, created_at, created_by FROM claim_proofs"
    " WHERE organization_id = :org AND project_id = :project AND kind = 'paper'",
    "SELECT 'claim', claim_id, 'section', section_id, '', NULL, '' FROM manuscript_section_claims"
    " WHERE organization_id = :org AND project_id = :project",
    "SELECT 'experiment', experiment_id, 'run', id, '', created_at, created_by FROM run"
    " WHERE organization_id = :org AND project_id = :project AND experiment_id IS NOT NULL",
    "SELECT 'ticket', ticket_id, 'run', id, '', created_at, created_by FROM run"
    " WHERE organization_id = :org AND project_id = :project AND ticket_id IS NOT NULL",
    "SELECT 'run', r.run_id, 'claim', p.claim_id, p.meaning, p.created_at, p.created_by"
    " FROM claim_proofs p JOIN run_result r"
    " ON r.organization_id = p.organization_id AND r.id = p.target_id"
    " WHERE p.organization_id = :org AND p.project_id = :project AND p.kind = 'run'",
)


def field_links(connection: Connection, organization_id: str, project_id: str) -> list[Link]:
    """Return the links that fields make in one project. Their `id` is empty."""
    values = {"org": organization_id, "project": project_id}
    return [
        Link(
            id="",
            project_id=project_id,
            from_kind=RecordKind(from_kind),
            from_id=from_id,
            to_kind=RecordKind(to_kind),
            to_id=to_id,
            meaning=meaning,
            created_by=created_by,
            created_at=created_at,
        )
        for query in _QUERIES
        for from_kind, from_id, to_kind, to_id, meaning, created_at, created_by in (
            connection.execute(text(query), values)
        )
    ]
