"""Rules of the educational document preparation service (lab01–lab05)."""

import base64
import binascii
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from uuid import uuid4

from settings import COUNTRIES, PROCESSING_DAYS


def processing_deadline(submitted_at: str) -> str:
    """Educational deadline: calendar days, without pauses or extensions."""
    return (
        datetime.fromisoformat(submitted_at) + timedelta(days=PROCESSING_DAYS)
    ).isoformat(timespec="seconds")


def uid() -> str:
    return str(uuid4())


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DomainError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise DomainError(message, status)


def text(value, label: str, limit: int = 4000, required: bool = True) -> str:
    require(isinstance(value, str), f"{label}: ожидается текст.")
    value = value.strip()
    require(
        (bool(value) or not required) and len(value) <= limit,
        (
            f"{label}: укажите от 1 до {limit} символов."
            if required
            else f"{label}: слишком длинный текст."
        ),
    )
    return value


class Role(StrEnum):
    APPLICANT = "APPLICANT"
    SPECIALIST = "SPECIALIST"


class ApplicationStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    NEEDS_SUPPLEMENT = "NEEDS_SUPPLEMENT"
    COMPLETED = "COMPLETED"


def deadline_fields(submitted_at: str, status: str) -> dict:
    due_at = processing_deadline(submitted_at)
    overdue = status != ApplicationStatus.COMPLETED and datetime.now(
        timezone.utc
    ) > datetime.fromisoformat(due_at)
    return dict(dueAt=due_at, overdue=overdue)


class ReviewState(StrEnum):
    OPEN = "OPEN"
    ASSESSED = "ASSESSED"
    SUPPLEMENT_REQUESTED = "SUPPLEMENT_REQUESTED"
    COMPLETED = "COMPLETED"


class Assessment(StrEnum):
    CONFORMS = "CONFORMS"
    NEEDS_CORRECTION = "NEEDS_CORRECTION"


CODES = ("5.1", "5.2", "5.3")
STATUSES = {
    ApplicationStatus.SUBMITTED: "Подана",
    ApplicationStatus.UNDER_REVIEW: "На проверке",
    ApplicationStatus.NEEDS_SUPPLEMENT: "Требует дополнения",
    ApplicationStatus.COMPLETED: "Завершена",
}
KINDS = {
    "5.1": {"Сертификат", "Документ о знаниях"},
    "5.2": {"Фото 3 × 4 см"},
    "5.3": {"Документ ИНН"},
}


@dataclass(frozen=True)
class Questionnaire:
    citizenship: str
    is_highly_qualified: bool
    is_resettlement_participant: bool
    has_language_document: bool
    has_inn: bool
    inn: str

    def to_payload(self) -> dict:
        """Keep the browser and stored JSON format independent of Python names."""
        return {
            "citizenship": self.citizenship,
            "isHighlyQualified": self.is_highly_qualified,
            "isResettlementParticipant": self.is_resettlement_participant,
            "hasLanguageDocument": self.has_language_document,
            "hasInn": self.has_inn,
            "inn": self.inn,
        }


@dataclass(frozen=True)
class User:
    id: str
    phone: str
    role: Role
    registered_at: str


@dataclass(frozen=True)
class Session:
    token_hash: str
    user: User
    csrf: str
    expires_at: float

    def isValid(self, timestamp: float) -> bool:
        return self.expires_at > timestamp


@dataclass(frozen=True)
class ChecklistItem:
    code: str
    required_action: str
    basis: str
    id: str = field(default_factory=uid)

    def to_payload(self):
        return dict(
            code=self.code, requiredAction=self.required_action, basis=self.basis
        )


@dataclass(frozen=True)
class NewDocument:
    checklist_code: str
    document_kind: str
    file_name: str
    media_type: str
    file_content: bytes


@dataclass(frozen=True)
class Document(NewDocument):
    id: str = field(default_factory=uid)
    attached_at: str = field(default_factory=now)


@dataclass(frozen=True)
class ApplicationVersion:
    number: int
    questionnaire: Questionnaire
    checklist: list[ChecklistItem]
    documents: list[Document]
    request_id: str | None
    id: str = field(default_factory=uid)
    submitted_at: str = field(default_factory=now)

    def has_evidence(self) -> bool:
        q = self.questionnaire
        attached = {
            (d.checklist_code, d.document_kind)
            for d in self.documents
            if d.file_content
        }
        return (
            q.has_inn
            and bool(re.fullmatch(r"[0-9]{12}", q.inn))
            and all(
                (code, SupplementValidator.document_kind(code, q)) in attached
                for code in ("5.1", "5.2")
            )
        )


@dataclass(frozen=True)
class SupplementContext:
    application: "Application"
    source_version: ApplicationVersion


@dataclass(frozen=True)
class SupplementCommand:
    application_id: str | None
    source_version_id: str | None
    request_id: str | None
    questionnaire: Questionnaire
    selected_document_ids: list[str]
    new_documents: list[NewDocument]


@dataclass(frozen=True)
class Finding:
    code: str
    assessment: Assessment
    comment: str
    id: str = field(default_factory=uid)


@dataclass(frozen=True)
class SupplementRequest:
    instructions: str
    id: str = field(default_factory=uid)
    requested_at: str = field(default_factory=now)


@dataclass(frozen=True)
class Conclusion:
    conclusion_text: str
    id: str = field(default_factory=uid)
    issued_at: str = field(default_factory=now)


@dataclass(frozen=True)
class StatusEvent:
    number: int
    previous_status: ApplicationStatus | None
    new_status: ApplicationStatus
    occurred_at: str
    comment: str
    id: str = field(default_factory=uid)


class ChecklistPolicy:
    def calculate(self, questionnaire: Questionnaire) -> list[ChecklistItem]:
        require(
            questionnaire.citizenship in COUNTRIES
            and not questionnaire.is_highly_qualified
            and not questionnaire.is_resettlement_participant,
            "Для услуги нужно гражданство одной из стран перечня ("
            + ", ".join(COUNTRIES)
            + ") и отсутствие обоих особых статусов.",
        )
        actions = [
            (
                "Приложить имеющийся документ о знаниях"
                if questionnaire.has_language_document
                else "Обратиться в образовательную организацию, сдать экзамен "
                "и получить сертификат о знаниях до подачи заявления на патент. "
                "Приложить сертификат к заявке на проверку комплекта."
            ),
            "Сделать и приложить цветные фотографии 3 × 4 см",
            (
                "Указать имеющийся ИНН"
                if questionnaire.has_inn
                else "Получить ИНН в территориальном органе ФНС и сообщить номер в дополнении"
            ),
        ]
        bases = [
            "Русский язык, история и основы законодательства России; "
            + (
                "имеющийся подтверждающий документ."
                if questionnaire.has_language_document
                else "документ отсутствует."
            ),
            "Цветные фотографии для заявления на патент.",
            (
                "ИНН указан в анкете; отдельный файл не обязателен."
                if questionnaire.has_inn
                else "ИНН отсутствует. Получение в территориальном органе ФНС вне сервиса."
            ),
        ]
        return [
            ChecklistItem(code, action, basis)
            for code, action, basis in zip(CODES, actions, bases)
        ]


class SupplementValidator:
    MAX_FILE = 5 * 1024 * 1024
    MAX_FILES = 12
    MAX_TOTAL_SIZE = 15 * 1024 * 1024

    def parse_questionnaire(self, command) -> Questionnaire:
        require(isinstance(command, dict), "Ожидается объект заявления.")
        raw = command.get("questionnaire")
        require(isinstance(raw, dict), "Заполните анкету.")
        flags = (
            "isHighlyQualified",
            "isResettlementParticipant",
            "hasLanguageDocument",
            "hasInn",
        )
        require(
            all(type(raw.get(flag)) is bool for flag in flags),
            "Заполните все признаки анкеты.",
        )
        country = text(raw.get("citizenship"), "Гражданство", 80)
        inn = text(raw.get("inn", ""), "ИНН", 12, False)
        require(
            not raw["hasInn"] or re.fullmatch(r"[0-9]{12}", inn),
            "ИНН физического лица должен содержать 12 цифр.",
        )
        require(raw["hasInn"] or not inn, "Уберите номер ИНН или отметьте его наличие.")
        return Questionnaire(country, *(raw[flag] for flag in flags), inn)

    def parse(self, command) -> SupplementCommand:
        questionnaire = self.parse_questionnaire(command)
        selected = command.get("selectedDocumentIds", [])
        new = command.get("newDocuments", [])
        require(
            isinstance(selected, list) and all(isinstance(i, str) for i in selected),
            "Некорректный выбор прежних файлов.",
        )
        require(len(selected) == len(set(selected)), "Файлы выбраны повторно.")
        require(
            isinstance(new, list) and len(new) + len(selected) <= self.MAX_FILES,
            "В версии допускается до 12 файлов.",
        )
        return SupplementCommand(
            command.get("applicationId"),
            command.get("sourceVersionId"),
            command.get("requestId"),
            questionnaire,
            selected,
            [self.validate_document(item, questionnaire) for item in new],
        )

    def validate(
        self, command: SupplementCommand, context: SupplementContext | None = None
    ) -> list[Document]:
        previous = {}
        if context:
            require(
                command.application_id == context.application.id
                and command.source_version_id == context.source_version.id,
                "Исходная версия не найдена в этой заявке.",
                409,
            )
            previous = {d.id: d for d in context.source_version.documents}
        require(
            set(command.selected_document_ids) <= previous.keys(),
            "Выбранный файл не принадлежит исходной версии.",
        )
        documents = [
            replace(previous[i], id=uid(), attached_at=now())
            for i in command.selected_document_ids
        ]
        for document in documents:
            require(
                document.document_kind
                == self.document_kind(document.checklist_code, command.questionnaire),
                "Вид прежнего файла 5.1 не соответствует новой анкете. Снимите отметку переноса и приложите подходящий документ.",
            )
        documents.extend(
            Document(
                d.checklist_code,
                d.document_kind,
                d.file_name,
                d.media_type,
                d.file_content,
            )
            for d in command.new_documents
        )
        require(
            sum(len(d.file_content) for d in documents) <= self.MAX_TOTAL_SIZE,
            "Общий размер файлов версии — до 15 МБ.",
        )
        return documents

    @staticmethod
    def document_kind(code, questionnaire):
        return {
            "5.1": (
                "Документ о знаниях"
                if questionnaire.has_language_document
                else "Сертификат"
            ),
            "5.2": "Фото 3 × 4 см",
            "5.3": "Документ ИНН",
        }[code]

    def validate_document(
        self, item: dict, questionnaire: Questionnaire
    ) -> NewDocument:
        """Validate one upload before it enters an immutable version."""
        require(isinstance(item, dict), "Некорректный файл.")
        code = item.get("code")
        require(code in CODES, "Проверьте пункт документа.")
        kind = self.document_kind(code, questionnaire)
        require(
            item.get("kind", kind) == kind,
            "Тип документа не соответствует пункту и анкете.",
        )
        name = text(item.get("fileName"), "Имя файла", 160)
        require(
            not any(character in name for character in "/\\\r\n\x00"),
            "Недопустимое имя файла.",
        )
        encoded = item.get("content")
        require(
            isinstance(encoded, str) and len(encoded) <= 7 * 1024 * 1024,
            "Файл слишком велик (максимум 5 МБ).",
        )
        try:
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise DomainError("Не удалось прочитать файл.") from None
        require(0 < len(content) <= self.MAX_FILE, "Файл пуст или больше 5 МБ.")
        formats = {
            "application/pdf": (".pdf", content.startswith(b"%PDF-")),
            "image/png": (".png", content.startswith(b"\x89PNG\r\n\x1a\n")),
            "image/jpeg": ((".jpg", ".jpeg"), content.startswith(b"\xff\xd8\xff")),
        }
        mime = item.get("mediaType")
        require(isinstance(mime, str) and mime in formats, "Разрешены PDF, PNG и JPEG.")
        extension, valid = formats[mime]
        require(
            name.lower().endswith(extension) and valid,
            "Содержимое файла не соответствует формату.",
        )
        return NewDocument(code, kind, name, mime, content)


@dataclass(frozen=True)
class Review:
    id: str
    version_id: str
    specialist_id: str
    state: ReviewState
    started_at: str
    assessed_at: str | None = None
    revision: int = 0
    findings: tuple[Finding, ...] = ()

    def assess(self, findings):
        require(
            isinstance(findings, list) and len(findings) <= 3,
            "Оцените до трёх пунктов.",
        )
        result = []
        for finding in findings:
            require(
                isinstance(finding, dict) and finding.get("code") in CODES,
                "Неизвестный пункт оценки.",
            )
            require(
                finding.get("assessment")
                in (Assessment.CONFORMS, Assessment.NEEDS_CORRECTION),
                "Выберите оценку пункта.",
            )
            comment = text(
                finding.get("comment", ""),
                "Комментарий",
                2000,
                finding["assessment"] == Assessment.NEEDS_CORRECTION,
            )
            result.append(
                Finding(
                    code=finding["code"],
                    assessment=Assessment(finding["assessment"]),
                    comment=comment,
                )
            )
        require(
            len({finding.code for finding in result}) == len(result),
            "Повторяющиеся пункты оценки.",
        )
        return replace(
            self, findings=tuple(result), state=ReviewState.ASSESSED, assessed_at=now()
        )

    def can_request_supplement(self):
        return len(self.findings) == 3 and any(
            finding.assessment == Assessment.NEEDS_CORRECTION
            for finding in self.findings
        )

    def can_complete(self, version: ApplicationVersion):
        return (
            version.id == self.version_id
            and {f.code for f in self.findings if f.assessment == Assessment.CONFORMS}
            == set(CODES)
            and version.has_evidence()
        )


@dataclass(frozen=True)
class ChangeSet:
    application: "Application"
    actor_id: str
    event: StatusEvent | None = None
    version: ApplicationVersion | None = None
    review: Review | None = None
    decision: SupplementRequest | Conclusion | None = None


@dataclass(frozen=True)
class Application:
    id: str
    applicant_id: str
    status: ApplicationStatus
    submitted_at: str
    version_id: str
    version_number: int
    event_number: int
    request: SupplementRequest | None
    review: Review | None

    def next_event(self, status, comment):
        return StatusEvent(self.event_number + 1, self.status, status, now(), comment)

    @classmethod
    def submit(cls, applicant_id, questionnaire, checklist, documents):
        version = ApplicationVersion(1, questionnaire, checklist, documents, None)
        event = StatusEvent(
            1, None, ApplicationStatus.SUBMITTED, version.submitted_at, "Заявка принята"
        )
        application = cls(
            id=uid(),
            applicant_id=applicant_id,
            status=event.new_status,
            submitted_at=version.submitted_at,
            version_id=version.id,
            version_number=version.number,
            event_number=event.number,
            request=None,
            review=None,
        )
        return ChangeSet(application, applicant_id, event, version=version)

    def _change(
        self, actor_id, event=None, *, version=None, review=None, decision=None
    ):
        """Keep the original snapshot intact until the transaction succeeds."""
        if review and self.review:
            review = replace(review, revision=self.review.revision + 1)
        updated = replace(
            self,
            status=event.new_status if event else self.status,
            event_number=event.number if event else self.event_number,
            version_id=version.id if version else self.version_id,
            version_number=version.number if version else self.version_number,
            request=decision if isinstance(decision, SupplementRequest) else None,
            review=review,
        )
        return ChangeSet(updated, actor_id, event, version, review, decision)

    def require_current_supplement(self, applicant_id, source_version_id, request_id):
        require(self.applicant_id == applicant_id, "Заявка не найдена.", 404)
        require(
            self.status == ApplicationStatus.NEEDS_SUPPLEMENT
            and source_version_id == self.version_id
            and self.request
            and request_id == self.request.id,
            "Заявка изменилась. Откройте её заново и проверьте принятую версию.",
            409,
        )

    def accept_supplement(
        self, applicant_id, command: SupplementCommand, checklist, documents
    ):
        self.require_current_supplement(
            applicant_id, command.source_version_id, command.request_id
        )
        return self._change(
            applicant_id,
            self.next_event(ApplicationStatus.SUBMITTED, "Принято дополнение"),
            version=ApplicationVersion(
                questionnaire=command.questionnaire,
                checklist=checklist,
                documents=documents,
                number=self.version_number + 1,
                request_id=self.request.id,
            ),
        )

    def start_review(self, specialist_id, version_id):
        require(
            self.status == ApplicationStatus.SUBMITTED
            and self.version_id == version_id,
            "Эту версию уже проверяют или заявка изменилась. Обновите страницу.",
            409,
        )
        return self._change(
            specialist_id,
            self.next_event(
                ApplicationStatus.UNDER_REVIEW, "Специалист начал проверку"
            ),
            review=Review(uid(), version_id, specialist_id, ReviewState.OPEN, now()),
        )

    def active_review(self, specialist_id, command):
        review = self.review
        require(
            self.status == ApplicationStatus.UNDER_REVIEW
            and review
            and review.specialist_id == specialist_id,
            "Проверка недоступна этому специалисту.",
            409,
        )
        require(
            command.get("sourceVersionId") == self.version_id
            and command.get("revision") == review.revision,
            "Оценка изменилась. Обновите заявку перед продолжением.",
            409,
        )
        return review

    def save_assessment(self, specialist_id, command):
        review = self.active_review(specialist_id, command)
        return self._change(
            specialist_id,
            review=review.assess(command.get("findings")),
        )

    def request_supplement(self, specialist_id, command):
        review = self.active_review(specialist_id, command)
        require(
            review.can_request_supplement(),
            "Сначала сохраните оценки всех трёх пунктов с хотя бы одним недостатком.",
        )
        instructions = text(command.get("text"), "Инструкции по дополнению")
        return self._change(
            specialist_id,
            self.next_event(ApplicationStatus.NEEDS_SUPPLEMENT, instructions),
            review=replace(review, state=ReviewState.SUPPLEMENT_REQUESTED),
            decision=SupplementRequest(instructions),
        )

    def complete(self, specialist_id, command, version: ApplicationVersion):
        review = self.active_review(specialist_id, command)
        require(
            version.id == self.version_id and review.can_complete(version),
            "Для заключения нужны три оценки «Соответствует», документ 5.1 по анкете, фото 5.2 и ИНН в последней версии.",
        )
        conclusion = text(command.get("text"), "Заключение")
        return self._change(
            specialist_id,
            self.next_event(
                ApplicationStatus.COMPLETED, "Выдано заключение о комплектности"
            ),
            review=replace(review, state=ReviewState.COMPLETED),
            decision=Conclusion(conclusion),
        )
