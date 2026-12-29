"""Application services and persistent educational SMS authentication."""

import hashlib
import re
import secrets
import time

from domain import (
    Application,
    ApplicationStatus,
    Role,
    Session,
    User,
    SupplementCommand,
    ChecklistPolicy,
    DomainError,
    SupplementValidator,
    deadline_fields,
    now,
    require,
    text,
    uid,
)


class SessionService:
    def __init__(self, repository):
        self.store = repository

    @staticmethod
    def phone(value):
        require(isinstance(value, str), "Укажите телефон.")
        value = re.sub(r"[ ()-]", "", value)
        require(
            re.fullmatch(r"\+[1-9][0-9]{9,14}", value),
            "Укажите телефон с кодом страны, например +79991234567.",
        )
        return value

    def send_code(self, command):
        phone = self.phone(command.get("phone"))
        mode = command.get("mode")
        require(mode in ("register", "login"), "Выберите вход или регистрацию.")
        self.store.begin()
        last = self.store.one(
            "SELECT createdAt FROM challenges WHERE phone=? ORDER BY createdAt DESC LIMIT 1",
            (phone,),
        )
        require(
            not last or time.time() - last["createdAt"] >= 2,
            "Подождите две секунды перед повторным запросом.",
            429,
        )
        challenge = uid()
        self.store.db.execute(
            "INSERT INTO challenges(id,phone,mode,createdAt,expiresAt) VALUES (?,?,?,?,?)",
            (challenge, phone, mode, time.time(), time.time() + 300),
        )
        self.store.commit()
        return dict(
            challengeId=challenge, message="Учебный SMS-код: 123456. Действует 5 минут."
        )

    def authenticate(self, command):
        text(command.get("challengeId"), "Запрос SMS", 80)
        self.store.begin()
        challenge = self.store.one(
            "SELECT * FROM challenges WHERE id=?", (command.get("challengeId"),)
        )
        require(
            challenge
            and not challenge["consumed"]
            and challenge["expiresAt"] > time.time()
            and challenge["attempts"] < 5,
            "Запросите новый SMS-код.",
            401,
        )
        if command.get("code") != "123456":
            self.store.db.execute(
                "UPDATE challenges SET attempts=attempts+1 WHERE id=?",
                (challenge["id"],),
            )
            self.store.commit()
            raise DomainError("Неверный код. Для учебной демонстрации: 123456.", 401)
        phone = challenge["phone"]
        user = (
            self.register(phone)
            if challenge["mode"] == "register"
            else self.login(phone)
        )
        self.store.db.execute(
            "UPDATE challenges SET consumed=1 WHERE id=?", (challenge["id"],)
        )
        token = secrets.token_urlsafe(32)
        session = Session(
            hashlib.sha256(token.encode()).hexdigest(),
            user,
            secrets.token_urlsafe(24),
            time.time() + 86400,
        )
        self.store.db.execute("DELETE FROM sessions WHERE expiresAt<=?", (time.time(),))
        self.store.db.execute(
            "INSERT INTO sessions VALUES (?,?,?,?)",
            (session.token_hash, user.id, session.csrf, session.expires_at),
        )
        self.store.commit()
        return token, dict(
            user=dict(
                id=user.id,
                phone=user.phone,
                role=user.role,
                registeredAt=user.registered_at,
            ),
            csrf=session.csrf,
        )

    def register(self, phone) -> User:
        require(
            not self.store.one("SELECT id FROM users WHERE phone=?", (phone,)),
            "Этот телефон зарегистрирован. Выберите «Вход».",
            409,
        )
        user = User(uid(), phone, Role.APPLICANT, now())
        self.store.db.execute(
            "INSERT INTO users(id,phone,role,registeredAt) VALUES (?,?,?,?)",
            (user.id, user.phone, user.role, user.registered_at),
        )
        return user

    def login(self, phone) -> User:
        row = self.store.one("SELECT * FROM users WHERE phone=?", (phone,))
        require(row, "Телефон не зарегистрирован. Выберите «Регистрация».", 401)
        return User(row["id"], row["phone"], Role(row["role"]), row["registeredAt"])

    def require_session(self, token) -> Session:
        row = self.store.one(
            "SELECT s.*,u.phone,u.role,u.registeredAt FROM sessions s JOIN users u ON u.id=s.userId WHERE tokenHash=?",
            (hashlib.sha256(token.encode()).hexdigest(),),
        )
        message = "Сеанс завершён. Войдите заново."
        require(row, message, 401)
        user = User(row["userId"], row["phone"], Role(row["role"]), row["registeredAt"])
        session = Session(row["tokenHash"], user, row["csrf"], row["expiresAt"])
        require(session.isValid(time.time()), message, 401)
        return session

    def require_applicant(self, session_token):
        return self.require_role(
            self.require_session(session_token).user, Role.APPLICANT
        )

    def require_specialist(self, session_token):
        return self.require_role(
            self.require_session(session_token).user, Role.SPECIALIST
        )

    @staticmethod
    def require_role(user, role):
        require(user.role == role, "Недостаточно прав для этой операции.", 403)
        return user


class SubmissionService:
    def __init__(self, repository):
        self.store = repository

    def submit(self, user, command):
        SessionService.require_role(user, Role.APPLICANT)
        validator = SupplementValidator()
        parsed = validator.parse(command)
        documents = validator.validate(parsed)
        questionnaire = parsed.questionnaire
        checklist = ChecklistPolicy().calculate(questionnaire)
        change = Application.submit(user.id, questionnaire, checklist, documents)
        self.store.save(change)
        self.store.commit()
        return change.application.id


class SupplementService:
    def __init__(self, repository):
        self.store = repository

    def submit(self, user: User, payload: dict):
        SessionService.require_role(user, Role.APPLICANT)
        source_id = text(payload.get("sourceVersionId"), "Исходная версия", 80)
        request_id = text(payload.get("requestId"), "Запрос дополнения", 80)
        context = self.store.load_supplement_context(payload["applicationId"], user)
        context.application.require_current_supplement(user.id, source_id, request_id)
        payload = dict(payload, sourceVersionId=source_id, requestId=request_id)
        validator = SupplementValidator()
        command: SupplementCommand = validator.parse(payload)
        documents = validator.validate(command, context)
        checklist = ChecklistPolicy().calculate(command.questionnaire)
        try:
            application = self.store.begin_and_lock(command.application_id, user)
            change = application.accept_supplement(
                user.id, command, checklist, documents
            )
            self.store.save(change)
            # Read our own version under the lock, before another review can start.
            result = self.store.view(change.application.id, user)
            self.store.commit()
        except Exception:
            self.store.rollback_if_active()
            raise
        return result


class SupplementController:
    def __init__(self, repository):
        self.store = repository

    def submit(self, session_token, command):
        user = SessionService(self.store).require_applicant(session_token)
        return SupplementService(self.store).submit(user, command)


class ReviewService:
    def __init__(self, repository):
        self.store = repository

    def start(self, user, application_id, command):
        return self._apply(
            user,
            application_id,
            Application.start_review,
            command.get("sourceVersionId"),
        )

    def save_assessment(self, user, application_id, command):
        return self._apply(user, application_id, Application.save_assessment, command)

    def request_supplement(self, user, application_id, command):
        return self._apply(
            user, application_id, Application.request_supplement, command
        )

    def complete(self, user, application_id, command):
        def issue(application, specialist_id, data):
            version = self.store.load_version(application.version_id)
            return application.complete(specialist_id, data, version)

        return self._apply(user, application_id, issue, command)

    def _apply(self, user: User, application_id, operation, argument):
        SessionService.require_role(user, Role.SPECIALIST)
        application = self.store.begin_and_lock_for_review(application_id, user)
        change = operation(application, user.id, argument)
        self.store.save(change)
        self.store.commit()
        return application_id


class ApplicationQueryService:
    def __init__(self, repository):
        self.store = repository

    def listCompleted(self, user: User):
        return self._select(user, "a.status='COMPLETED'")

    def listPending(self, user: User):
        SessionService.require_role(user, Role.SPECIALIST)
        return self._select(user, "a.status!='COMPLETED'")

    def list_applications(self, user: User):
        if user.role == Role.SPECIALIST:
            return self.listPending(user)
        return self._select(user, "1")

    def _select(self, user, condition):
        specialist = user.role == Role.SPECIALIST
        fields = "a.*,u.phone AS applicantPhone" if specialist else "a.*"
        query = f"SELECT {fields} FROM applications a JOIN users u ON u.id=a.applicantId WHERE {condition}"
        params = ()
        if not specialist:
            query += " AND a.applicantId=?"
            params = (user.id,)
        applications = self.store.many(
            query + " ORDER BY a.submittedAt DESC,a.id", params
        )
        for application in applications:
            application.update(
                deadline_fields(application["submittedAt"], application["status"])
            )
        return applications

    def dashboard(self, user, completed):
        self.store.db.execute("BEGIN")
        applications = (
            self.listCompleted(user) if completed else self.list_applications(user)
        )
        query = (
            "SELECT count(*) FILTER (WHERE status!='COMPLETED') AS active, "
            "count(*) FILTER (WHERE status='NEEDS_SUPPLEMENT') AS corrections, "
            "count(*) FILTER (WHERE status='COMPLETED') AS completed FROM applications"
        )
        stats = (
            self.store.one(query)
            if user.role == Role.SPECIALIST
            else self.store.one(query + " WHERE applicantId=?", (user.id,))
        )
        self.store.commit()
        return dict(applications=applications, stats=stats)

    def open_supplement(self, user: User, application_id):
        SessionService.require_role(user, Role.APPLICANT)
        application = self.get_own_application(user, application_id)
        require(
            application["status"] == ApplicationStatus.NEEDS_SUPPLEMENT
            and application["request"],
            "Дополнение сейчас недоступно. Откройте актуальную заявку.",
            409,
        )
        return application

    def get_own_application(self, user, application_id):
        # A read transaction keeps versions, status and history in a consistent snapshot.
        self.store.db.execute("BEGIN")
        result = self.store.view(application_id, user)
        self.store.commit()
        return result
