exec(
+        select(Int
erviewEvaluator.eva
luator_id)
+        .where(Int
erviewEvaluator.int
erview_id == interv
iew.id)
+    ).all():
+        raise HTTP
Exception(status.HT
TP_403_FORBIDDEN, "
Evaluator is not as
signed to this inte
rview")
+    if session.exe
c(
+        select(Eva
luation).where(
+            Evalua
tion.interview_id =
= interview.id,
+            Evalua
tion.evaluator_id =
= evaluator.id,
+        )
+    ).first():
+        raise HTTP
Exception(status.HT
TP_409_CONFLICT, "E
valuation already s
ubmitted")
+    form = session
.get(EvaluationForm
, data.form_id)
+    if form is Non
e or not form.is_ac
tive or form.stage 
!= interview.stage:
+        raise HTTP
Exception(status.HT
TP_422_UNPROCESSABL
E_ENTITY, "Evaluati
on form does not ma
tch the interview s
tage")
+
+    criteria = ses
sion.exec(
+        select(Eva
luationCriterion).w
here(EvaluationCrit
erion.form_id == fo
rm.id)
+    ).all()
+    by_id = {crite
rion.id: criterion 
for criterion in cr
iteria}
+    scores = {scor
e.criterion_id: sco
re for score in dat
a.criteria}
+    if len(scores)
 != len(data.criter
ia):
+        raise HTTP
Exception(status.HT
TP_422_UNPROCESSABL
E_ENTITY, "Duplicat
e criterion scores 
are not allowed")
+    if not set(sco
res).issubset(by_id
):
+        raise HTTP
Exception(status.HT
TP_422_UNPROCESSABL
E_ENTITY, "Unknown 
evaluation criterio
n")
+    required_ids =
 {criterion.id for 
criterion in criter
ia if criterion.is_
required}
+    if not require
d_ids.issubset(scor
es):
+        raise HTTP
Exception(status.HT
TP_422_UNPROCESSABL
E_ENTITY, "All requ
ired criteria must 
be scored")
+    for criterion_
id, score in scores
.items():
+        if score.s
core > by_id[criter
ion_id].max_score:
+            raise 
HTTPException(
+                st
atus.HTTP_422_UNPRO
CESSABLE_ENTITY,
+                f"
Score exceeds maxim
um for {by_id[crite
rion_id].name}",
+            )
+
+    normalized = [
+        {
+            "crite
rion_id": str(crite
rion_id),
+            "name"
: by_id[criterion_i
d].name,
+            "score
": score.score,
+            "max_s
core": by_id[criter
ion_id].max_score,
+            "comme
nt": score.comment,
+        }
+        for criter
ion_id, score in sc
ores.items()
+    ]
+    overall_score 
= round(
+        sum(item["
score"] / item["max
_score"] for item i
n normalized)
+        / len(norm
alized)
+        * 100,
+        2,
+    )
+    evaluation = E
valuation(
+        applicatio
n_id=interview.appl
ication_id,
+        interview_
id=interview.id,
+        evaluator_
id=evaluator.id,
+        form_id=fo
rm.id,
+        criteria=n
ormalized,
+        overall_sc
ore=overall_score,
+        recommenda
tion=data.recommend
ation,
+        comments=d
ata.comments,
+    )
+    session.add(ev
aluation)
+    session.flush(
)
+    if _all_interv
iews_evaluated(sess
ion, interview.appl
ication_id):
+        applicatio
n = get_application
(session, interview
.application_id)
+        if applica
tion.status not in 
(
+            Applic
ationStatus.ACCEPTE
D,
+            Applic
ationStatus.REJECTE
D,
+            Applic
ationStatus.EVALUAT
ION_PENDING,
+        ):
+            old_st
atus = application.
status
+            applic
ation.status = Appl
icationStatus.EVALU
ATION_PENDING
+            sessio
n.add(application)
+            sessio
n.add(ApplicationSt
atusHistory(
+                ap
plication_id=applic
ation.id,
+                ol
d_status=old_status
,
+                ne
w_status=applicatio
n.status,
+                ch
anged_by=user.id,
+                co
mment="All assigned
 evaluators submitt
ed their evaluation
s",
+            ))
+    session.commit
()
+    session.refres
h(evaluation)
+    return evaluat
ion
+
+
+@router.get(
+    "/applications
/{application_id}/e
valuation-summary",
+    response_model
=EvaluationSummaryR
ead,
+)
+def evaluation_sum
mary(application_id
: UUID, session: Se
ssionDep, user: Eva
luationViewer):
+    get_applicatio
n(session, applicat
ion_id)
+    evaluations = 
session.exec(
+        select(Eva
luation)
+        .where(Eva
luation.application
_id == application_
id)
+        .order_by(
Evaluation.submitte
d_at)
+    ).all()
+    scores = [item
.overall_score for 
item in evaluations
]
+    return Evaluat
ionSummaryRead(
+        applicatio
n_id=application_id
,
+        evaluation
_count=len(evaluati
ons),
+        average_sc
ore=round(sum(score
s) / len(scores), 2
) if scores else No
ne,
+        evaluation
s=evaluations,
+    )
+
+
+@router.post(
+    "/applications
/{application_id}/d
ecision-manager",
+    response_model
=FinalDecisionRead,
+)
+def assign_decisio
n_manager(
+    application_id
: UUID,
+    data: Decision
ManagerAssignment,
+    session: Sessi
onDep,
+    user: FormMana
ger,
+):
+    if user.role !
= UserRole.HR_DIREC
TOR:
+        raise HTTP
Exception(status.HT
TP_403_FORBIDDEN, "
Only HR can assign 
the department head
")
+    get_applicatio
n(session, applicat
ion_id)
+    manager = sess
ion.get(User, data.
manager_id)
+    if manager is 
None or manager.rol
e != UserRole.MANAG
ER:
+        raise HTTP
Exception(status.HT
TP_422_UNPROCESSABL
E_ENTITY, "User mus
t be a department h
ead")
+    decision = ses
sion.exec(
+        select(Fin
alDecision).where(F
inalDecision.applic
ation_id == applica
tion_id)
+    ).first()
+    if decision is
 None:
+        decision =
 FinalDecision(appl
ication_id=applicat
ion_id)
+    if decision.de
cision is not None:
+        raise HTTP
Exception(status.HT
TP_409_CONFLICT, "D
ecision is already 
final")
+    if decision.ma
nager_assigned_id !
= manager.id:
+        decision.m
anager_decision = N
one
+        decision.m
anager_comment = No
ne
+        decision.m
anager_decided_by =
 None
+        decision.m
anager_decided_at =
 None
+    decision.manag
er_assigned_id = ma
nager.id
+    session.add(de
cision)
+    notify_users(
+        session,
+        [manager],
+        "Final dec
ision participation
 assigned",
+        "You have 
been assigned to pa
rticipate in the fi
nal hiring decision
.",
+        "applicati
on",
+        applicatio
n_id,
+    )
+    session.commit
()
+    session.refres
h(decision)
+    return decisio
n
+
+
+@router.post(
+    "/applications
/{application_id}/d
ecision",
+    response_model
=FinalDecisionRead,
+)
+def submit_decisio
n_vote(
+    application_id
: UUID,
+    data: Decision
VoteCreate,
+    session: Sessi
onDep,
+    user: CurrentU
ser,
+):
+    if user.role n
ot in (UserRole.HR_
DIRECTOR, UserRole.
MANAGER):
+        raise HTTP
Exception(status.HT
TP_403_FORBIDDEN, "
Only HR and the ass
igned department he
ad may decide")
+    application = 
get_application(ses
sion, application_i
d)
+    if application
.status in (Applica
tionStatus.ACCEPTED
, ApplicationStatus
.REJECTED):
+        raise HTTP
Exception(status.HT
TP_409_CONFLICT, "A
pplication already 
has a final status"
)
+    if not _all_in
terviews_evaluated(
session, applicatio
n_id):
+        raise HTTP
Exception(
+            status
.HTTP_409_CONFLICT,
+            "All s
cheduled interviews
 and evaluations mu
st be complete befo
re a final decision
",
+        )
+    decision = ses
sion.exec(
+        select(Fin
alDecision).where(F
inalDecision.applic
ation_id == applica
tion_id)
+    ).first()
+    if decision is
 None:
+        decision =
 FinalDecision(appl
ication_id=applicat
ion_id)
+    if user.role =
= UserRole.HR_DIREC
TOR:
+        decision.h
r_decision = data.d
ecision
+        decision.h
r_comment = data.co
mment
+        decision.h
r_decided_by = user
.id
+        decision.h
r_decided_at = utcn
ow()
+    else:
+        if decisio
n.manager_assigned_
id != user.id:
+            raise 
HTTPException(statu
s.HTTP_403_FORBIDDE
N, "You are not the
 department head as
signed to this appl
ication")
+        decision.m
anager_decision = d
ata.decision
+        decision.m
anager_comment = da
ta.comment
+        decision.m
anager_decided_by =
 user.id
+        decision.m
anager_decided_at =
 utcnow()
+
+    decision.decis
ion = None
+    decision.final
ized_at = None
+    if (
+        decision.h
r_decision is not N
one
+        and decisi
on.manager_decision
 is not None
+        and decisi
on.hr_decision == d
ecision.manager_dec
ision
+    ):
+        decision.d
ecision = decision.
hr_decision
+        decision.f
inalized_at = utcno
w()
+        new_status
 = (
+            Applic
ationStatus.ACCEPTE
D
+            if dec
ision.decision == F
inalDecisionValue.A
CCEPT
+            else A
pplicationStatus.RE
JECTED
+        )
+        session.ad
d(ApplicationStatus
History(
+            applic
ation_id=applicatio
n.id,
+            old_st
atus=application.st
atus,
+            new_st
atus=new_status,
+            change
d_by=user.id,
+            commen
t="; ".join(filter(
None, (decision.hr_
comment, decision.m
anager_comment))),
+        ))
+        applicatio
n.status = new_stat
us
+        session.ad
d(application)
+        candidate 
= session.get(Candi
date, application.c
andidate_id)
+        candidate_
user = session.get(
User, candidate.use
r_id) if candidate 
is not None else No
ne
+        if candida
te_user is not None
:
+            notify
_users(
+                se
ssion,
+                [c
andidate_user],
+                "A
pplication decision
",
+                f"
Your application ha
s been {new_status.
value}.",
+                "a
pplication",
+                ap
plication.id,
+            )
+
+    session.add(de
cision)
+    session.commit
()
+    session.refres
h(decision)
+    return decisio
n
\ No newline at end
 of file
diff --git a/backen
d/app/api/v1/interv
iews.py b/backend/a
pp/api/v1/interview
s.py
index e69de29..376f
b4a 100644
--- a/backend/app/a
pi/v1/interviews.py
+++ b/backend/app/a
pi/v1/interviews.py
@@ -0,0 +1,524 @@
+from datetime impo
rt datetime, timezo
ne
+from typing import
 Annotated
+from uuid import U
UID
+
+from fastapi impor
t APIRouter, Depend
s, HTTPException, s
tatus
+from sqlmodel impo
rt select
+
+from app.api.v1.ap
plications import g
et_application
+from app.core.depe
ndencies import Cur
rentUser, SessionDe
p, require_permissi
on
+from app.models.ap
plication import Ap
plication, Applicat
ionStatus, Applicat
ionStatusHistory
+from app.models.co
ndidate import Cand
idate
+from app.models.in
terview import (
+    Evaluator,
+    EvaluatorAvail
ability,
+    Interview,
+    InterviewEvalu
ator,
+    InterviewStatu
s,
+    InterviewStatu
sHistory,
+)
+from app.models.us
er import Permissio
n, User, UserRole, 
utcnow
+from app.schemas.i
nterview import (
+    AvailabilityCr
eate,
+    AvailabilityRe
ad,
+    EvaluatorAssig
nment,
+    EvaluatorCreat
e,
+    EvaluatorRead,
+    InterviewCance
l,
+    InterviewCreat
e,
+    InterviewRead,
+    InterviewStatu
sHistoryRead,
+    RescheduleRequ
est,
+)
+from app.services.
notifications impor
t notify_users
+
+router = APIRouter
(tags=["interviews"
])
+
+Scheduler = Annota
ted[User, Depends(r
equire_permission(P
ermission.INTERVIEW
_SCHEDULE))]
+EvaluatorUser = An
notated[User, Depen
ds(require_permissi
on(Permission.EVALU
ATION_SUBMIT))]
+EvaluatorCoordinat
or = Annotated[
+    User, Depends(
require_permission(
Permission.EVALUATI
ON_COORDINATE))
+]
+
+
+def _as_utc(value:
 datetime) -> datet
ime:
+    if value.tzinf
o is None:
+        return val
ue.replace(tzinfo=t
imezone.utc)
+    return value.a
stimezone(timezone.
utc)
+
+
+def _evaluator_ids
(session, interview
_id: UUID) -> list[
UUID]:
+    return session
.exec(
+        select(Int
erviewEvaluator.eva
luator_id)
+        .where(Int
erviewEvaluator.int
erview_id == interv
iew_id)
+    ).all()
+
+
+def _read_intervie
w(session, intervie
w: Interview) -> In
terviewRead:
+    return Intervi
ewRead(
+        id=intervi
ew.id,
+        applicatio
n_id=interview.appl
ication_id,
+        stage=inte
rview.stage,
+        starts_at=
interview.starts_at
,
+        ends_at=in
terview.ends_at,
+        location=i
nterview.location,
+        status=int
erview.status,
+        created_by
=interview.created_
by,
+        evaluator_
ids=_evaluator_ids(
session, interview.
id),
+    )
+
+
+def _participants(
session, interview:
 Interview) -> list
[User]:
+    application = 
get_application(ses
sion, interview.app
lication_id)
+    candidate = se
ssion.get(Candidate
, application.candi
date_id)
+    users = [sessi
on.get(User, candid
ate.user_id)]
+    evaluator_ids 
= _evaluator_ids(se
ssion, interview.id
)
+    if evaluator_i
ds:
+        users.exte
nd(session.exec(
+            select
(User)
+            .join(
Evaluator, Evaluato
r.user_id == User.i
d)
+            .where
(Evaluator.id.in_(e
valuator_ids))
+        ).all())
+    return [user f
or user in users if
 user is not None]
+
+
+def _ensure_slot_i
s_free(
+    session,
+    application: A
pplication,
+    evaluator_ids:
 list[UUID],
+    starts_at: dat
etime,
+    ends_at: datet
ime,
+    exclude_interv
iew_id: UUID | None
 = None,
+) -> None:
+    start, end = _
as_utc(starts_at), 
_as_utc(ends_at)
+
+    for evaluator_
id in evaluator_ids
:
+        availabili
ties = session.exec
(
+            select
(EvaluatorAvailabil
ity).where(
+                Ev
aluatorAvailability
.evaluator_id == ev
aluator_id
+            )
+        ).all()
+        if not any
(
+            _as_ut
c(item.starts_at) <
= start and _as_utc
(item.ends_at) >= e
nd
+            for it
em in availabilitie
s
+        ):
+            raise 
HTTPException(
+                st
atus.HTTP_409_CONFL
ICT,
+                f"
Evaluator {evaluato
r_id} is not availa
ble for the full sl
ot",
+            )
+
+        query = (
+            select
(Interview)
+            .join(
InterviewEvaluator,
 InterviewEvaluator
.interview_id == In
terview.id)
+            .where
(
+                In
terviewEvaluator.ev
aluator_id == evalu
ator_id,
+                In
terview.status == I
nterviewStatus.SCHE
DULED,
+            )
+        )
+        if exclude
_interview_id is no
t None:
+            query 
= query.where(Inter
view.id != exclude_
interview_id)
+        for other 
in session.exec(que
ry).all():
+            if _as
_utc(other.starts_a
t) < end and start 
< _as_utc(other.end
s_at):
+                ra
ise HTTPException(s
tatus.HTTP_409_CONF
LICT, "Evaluator ha
s a scheduling conf
lict")
+
+    query = (
+        select(Int
erview)
+        .join(Appl
ication, Interview.
application_id == A
pplication.id)
+        .where(
+            Applic
ation.candidate_id 
== application.cand
idate_id,
+            Interv
iew.status == Inter
viewStatus.SCHEDULE
D,
+        )
+    )
+    if exclude_int
erview_id is not No
ne:
+        query = qu
ery.where(Interview
.id != exclude_inte
rview_id)
+    for other in s
ession.exec(query).
all():
+        if _as_utc
(other.starts_at) <
 end and start < _a
s_utc(other.ends_at
):
+            raise 
HTTPException(statu
s.HTTP_409_CONFLICT
, "Candidate has a 
scheduling conflict
")
+
+
+def _record_interv
iew_history(
+    session: Sessi
onDep,
+    interview: Int
erview,
+    user: User,
+    comment: str |
 None,
+) -> None:
+    session.add(In
terviewStatusHistor
y(
+        interview_
id=interview.id,
+        starts_at=
interview.starts_at
,
+        ends_at=in
terview.ends_at,
+        status=int
erview.status,
+        changed_by
=user.id,
+        comment=co
mment,
+    ))
+
+
+def _notify_interv
iew(session, interv
iew: Interview, sub
ject: str, message:
 str) -> None:
+    notify_users(
+        session,
+        _participa
nts(session, interv
iew),
+        subject,
+        message,
+        "interview
",
+        interview.
id,
+    )
+
+
+@router.post("/eva
luators", response_
model=EvaluatorRead
, status_code=statu
s.HTTP_201_CREATED)
+def create_evaluat
or(data: EvaluatorC
reate, session: Ses
sionDep, user: Eval
uatorCoordinator):
+    account = sess
ion.get(User, data.
user_id)
+    if account is 
None:
+        raise HTTP
Exception(status.HT
TP_404_NOT_FOUND, "
User not found")
:from datetime import datetime
from uuid import UUID

from sqlmodel import SQLModel


class NotificationRead(SQLModel):
    id: UUID
    subject: str
    message: str
    related_type: str
    related_id: UUID
    email_status: str
    email_error: str | None
    created_at: datetime
    read_at: datetime | None
