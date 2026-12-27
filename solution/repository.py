"""SQLite persistence; one connection and transaction per operation."""

import json
import sqlite3
from pathlib import Path

from domain import (
    Application,
    ApplicationStatus,
    Assessment,
    Role,
    ReviewState,
    ApplicationVersion,
    ChangeSet,
    ChecklistItem,
    Document,
    Questionnaire,
    Review,
    Finding,
    SupplementContext,
    SupplementRequest,
    User,
    now,
    deadline_fields,
    require,
    uid,
)


class ApplicationRepository:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=15000")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.rollback_if_active()
        self.db.close()

    def initialize(self, specialist_phone):
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(
            Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        )
        self.db.execute(
            "INSERT OR IGNORE INTO users VALUES (?,?,?,?)",
            (uid(), specialist_phone, Role.SPECIALIST, now()),
        )
        user = self.one("SELECT * FROM users WHERE phone=?", (specialist_phone,))
        require(
            user["role"] == Role.SPECIALIST, "Телефон специалиста занят заявителем."
        )

    def one(self, sql, params=()):
        row = self.db.execute(sql, params).fetchone()
        return dict(row) if row else None

    def many(self, sql, params=()):
        return [dict(row) for row in self.db.execute(sql, params)]

    def begin(self):
        self.db.execute("BEGIN IMMEDIATE")

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    def rollback_if_active(self):
        if self.db.in_transaction:
            self.rollback()

    def permitted(self, application_id, user):
        application = self.one(
            "SELECT * FROM applications WHERE id=?", (application_id,)
        )
        require(
            application
            and (user.role == Role.SPECIALIST or application["applicantId"] == user.id),
            "Заявка не найдена.",
            404,
        )
        application.update(
            deadline_fields(application["submittedAt"], application["status"])
        )
        return application

    def version(self, version_id, content=False):
        version = self.one("SELECT * FROM versions WHERE id=?", (version_id,))
        version["questionnaire"] = json.loads(version["questionnaire"])
        version["checklist"] = self.many(
            "SELECT * FROM checklist_items WHERE versionId=? ORDER BY code",
            (version_id,),
        )
        fields = (
            "d.*"
            if content
            else "d.id,d.kind,d.fileName,d.mediaType,length(d.content) AS size,d.attachedAt"
        )
        version["documents"] = self.many(
            f"SELECT {fields},i.code FROM documents d JOIN checklist_items i "
            "ON i.id=d.itemId WHERE d.versionId=? ORDER BY d.attachedAt,d.id",
            (version_id,),
        )
        version["reviews"] = self.many(
            "SELECT r.*,u.phone AS specialistPhone FROM reviews r JOIN users u "
            "ON u.id=r.specialistId WHERE versionId=? ORDER BY startedAt,id",
            (version_id,),
        )
        for review in version["reviews"]:
            review["findings"] = self.many(
                "SELECT f.*,i.code FROM findings f JOIN checklist_items i "
                "ON i.id=f.itemId WHERE reviewId=? ORDER BY i.code",
                (review["id"],),
            )
            review["request"] = self.one(
                "SELECT * FROM supplement_requests WHERE reviewId=?", (review["id"],)
            )
            review["conclusion"] = self.one(
                "SELECT * FROM conclusions WHERE reviewId=?", (review["id"],)
            )
        return version

    def view(self, application_id, user):
        application = self.permitted(application_id, user)
        application["applicantPhone"] = self.one(
            "SELECT phone FROM users WHERE id=?", (application["applicantId"],)
        )["phone"]
        application["versions"] = [
            self.version(version["id"])
            for version in self.many(
                "SELECT id FROM versions WHERE applicationId=? ORDER BY number",
                (application_id,),
            )
        ]
        application["latest"] = application["versions"][-1]
        reviews = application["latest"]["reviews"]
        application["review"] = reviews[-1] if reviews else None
        application["request"] = (
            application["review"]["request"] if application["review"] else None
        )
        application["conclusion"] = self.one(
            "SELECT * FROM conclusions WHERE applicationId=?", (application_id,)
        )
        application["history"] = self.many(
            "SELECT e.*,u.phone AS actorPhone,u.role AS actorRole FROM status_events e "
            "JOIN users u ON u.id=e.initiatorId WHERE applicationId=? ORDER BY number",
            (application_id,),
        )
        return application

    def load_supplement_context(
        self, application_id, user: User, source_version_id
    ) -> SupplementContext:
        self.permitted(application_id, user)
        row = self.one(
            "SELECT id FROM versions WHERE applicationId=? AND id=?",
            (application_id, source_version_id),
        )
        require(row, "Исходная версия не найдена в этой заявке.", 409)
        data = self.version(row["id"], content=True)
        q = data["questionnaire"]
        version = ApplicationVersion(
            data["number"],
            Questionnaire(
                q["citizenship"],
                q["isHighlyQualified"],
                q["isResettlementParticipant"],
                q["hasLanguageDocument"],
                q["hasInn"],
                q["inn"],
            ),
            [
                ChecklistItem(i["code"], i["requiredAction"], i["basis"], i["id"])
                for i in data["checklist"]
            ],
            [
                Document(
                    d["code"],
                    d["kind"],
                    d["fileName"],
                    d["mediaType"],
                    d["content"],
                    d["id"],
                    d["attachedAt"],
                )
                for d in data["documents"]
            ],
            data["requestId"],
            data["id"],
            data["submittedAt"],
        )
        return SupplementContext(application_id, user.id, version)

    def begin_and_lock(self, application_id, user: User):
        self.begin()
        data = self.permitted(application_id, user)
        version = self.one(
            "SELECT id,number FROM versions WHERE applicationId=? ORDER BY number DESC LIMIT 1",
            (application_id,),
        )
        event = self.one(
            "SELECT max(number) AS number FROM status_events WHERE applicationId=?",
            (application_id,),
        )
        row = self.one(
            "SELECT * FROM reviews WHERE versionId=? ORDER BY startedAt DESC,id DESC LIMIT 1",
            (version["id"],),
        )
        review = request = None
        if row:
            findings = self.many(
                "SELECT f.*,i.code FROM findings f JOIN checklist_items i ON i.id=f.itemId WHERE reviewId=?",
                (row["id"],),
            )
            review = Review(
                row["id"],
                version["id"],
                row["specialistId"],
                ReviewState(row["state"]),
                row["startedAt"],
                row["assessedAt"],
                row["revision"],
                tuple(
                    Finding(
                        f["code"], Assessment(f["assessment"]), f["comment"], f["id"]
                    )
                    for f in findings
                ),
            )
            result = self.one(
                "SELECT * FROM supplement_requests WHERE reviewId=?", (review.id,)
            )
            if result:
                request = SupplementRequest(
                    result["instructions"], result["id"], result["requestedAt"]
                )
        return Application(
            application_id,
            data["applicantId"],
            ApplicationStatus(data["status"]),
            data["submittedAt"],
            version["id"],
            version["number"],
            event["number"],
            request,
            review,
        )

    def begin_and_lock_for_review(self, application_id, user: User):
        return self.begin_and_lock(application_id, user)

    def save(self, change: ChangeSet) -> None:
        """Persist a change within the caller's transaction; do not commit here."""
        if not self.db.in_transaction:
            self.begin()
        if change.version and change.version.number == 1:
            self.db.execute(
                "INSERT INTO applications VALUES (?,?,?,?)",
                (
                    change.application.id,
                    change.application.applicant_id,
                    change.application.status,
                    change.application.submitted_at,
                ),
            )
        if change.version:
            self._save_version(change)
        if change.review:
            self._save_review(change)
        if change.decision:
            self._save_decision(change)
        if change.event:
            self._save_status(change)

    def _save_version(self, change: ChangeSet) -> None:
        version = change.version
        version_id = version.id
        self.db.execute(
            "INSERT INTO versions VALUES (?,?,?,?,?,?)",
            (
                version_id,
                change.application.id,
                version.request_id,
                version.number,
                json.dumps(version.questionnaire.to_payload(), ensure_ascii=False),
                version.submitted_at,
            ),
        )
        items = {}
        for item in version.checklist:
            item_id = item.id
            items[item.code] = item_id
            self.db.execute(
                "INSERT INTO checklist_items VALUES (?,?,?,?,?)",
                (
                    item_id,
                    version_id,
                    item.code,
                    item.required_action,
                    item.basis,
                ),
            )
        for document in version.documents:
            self.db.execute(
                "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)",
                (
                    document.id,
                    version_id,
                    items[document.checklist_code],
                    document.document_kind,
                    document.file_name,
                    document.media_type,
                    document.file_content,
                    document.attached_at,
                ),
            )

    def _save_review(self, change: ChangeSet) -> None:
        review = change.review
        if review.state == ReviewState.OPEN:
            self.db.execute(
                "INSERT INTO reviews VALUES (?,?,?,?,?,?,?)",
                (
                    review.id,
                    review.version_id,
                    review.specialist_id,
                    review.state,
                    review.started_at,
                    None,
                    0,
                ),
            )
        elif change.decision:
            self.db.execute(
                "UPDATE reviews SET state=?,revision=? WHERE id=?",
                (review.state, review.revision, review.id),
            )
        else:
            self.db.execute(
                "UPDATE reviews SET state=?,assessedAt=?,revision=? WHERE id=?",
                (review.state, review.assessed_at, review.revision, review.id),
            )
            self.db.execute("DELETE FROM findings WHERE reviewId=?", (review.id,))
            items = {
                item["code"]: item["id"]
                for item in self.many(
                    "SELECT * FROM checklist_items WHERE versionId=?",
                    (review.version_id,),
                )
            }
            for finding in review.findings:
                self.db.execute(
                    "INSERT INTO findings VALUES (?,?,?,?,?)",
                    (
                        finding.id,
                        review.id,
                        items[finding.code],
                        finding.assessment,
                        finding.comment,
                    ),
                )

    def _save_decision(self, change: ChangeSet) -> None:
        decision = change.decision
        if isinstance(decision, SupplementRequest):
            self.db.execute(
                "INSERT INTO supplement_requests VALUES (?,?,?,?)",
                (
                    decision.id,
                    change.review.id,
                    decision.instructions,
                    decision.requested_at,
                ),
            )
        else:
            self.db.execute(
                "INSERT INTO conclusions VALUES (?,?,?,?,?)",
                (
                    decision.id,
                    change.review.id,
                    change.application.id,
                    decision.conclusion_text,
                    decision.issued_at,
                ),
            )

    def _save_status(self, change: ChangeSet) -> None:
        event = change.event
        self.db.execute(
            "INSERT INTO status_events VALUES (?,?,?,?,?,?,?,?)",
            (
                event.id,
                change.application.id,
                change.actor_id,
                event.number,
                event.previous_status,
                event.new_status,
                event.occurred_at,
                event.comment,
            ),
        )
        self.db.execute(
            "UPDATE applications SET status=? WHERE id=?",
            (change.application.status, change.application.id),
        )
