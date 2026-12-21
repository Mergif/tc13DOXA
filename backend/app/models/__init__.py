# Import table models here so they register with SQLModel.metadata.
# Order follows the foreign-key dependencies (base first: naming convention).
import app.models.base  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.recruitment import RecruitmentRequest, RecruitmentRequestStatus  # noqa: F401
from app.models.candidate import CandidateDocument, CandidateProfile  # noqa: F401
from app.models.job import JobPosting, JobProfile, RecruitmentStrategy  # noqa: F401
from app.models.application import Application, ApplicationStatusHistory, ScreeningReview  # noqa: F401
from app.models.interview import Interview  # noqa: F401
from app.models.evaluation import Evaluation  # noqa: F401
from app.models.notification import Notification  # noqa: F401
