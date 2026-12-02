"""
UpNote - an unofficial, from-scratch Python client for the PRONOTE protocol.

Public API:

    from upnote import login, get_user, get_timetable, NOTSpace

    session = login(
        "https://demo.index-education.net/pronote/eleve.html",
        "demonstration",
        "pronotevs",
        workspace_type=NOTSpace.STUDENT,
    )
    user = get_user(session)
    lessons = get_timetable(session, user.resource, week_number=12)

See the README for a quick start and docs/PROTOCOL.md for the protocol write-up.
"""

from .client import CAS, Instance, login, login_ent
from .constants import NOTSpace
from .ent import EntLoginError, EntProvider, cas_provider
from .geolocation import GeoInstance, find_instances
from .grades import Grade, GradesOverview, GradeValue, Period, SubjectAverage, get_grades, get_periods
from .homework import (
    AttachmentContent,
    AttachmentTooLarge,
    Homework,
    HomeworkAttachment,
    attachment_file_url,
    fetch_attachment,
    get_homework,
    set_homework_done,
)
from .mobile import (
    MobileToken,
    QrCodeError,
    QrCredentials,
    decode_qrcode,
    generate_qrcode,
    login_qrcode,
    login_token,
    new_device_uuid,
)
from .session import PronoteError as UpNoteError
from .session import PronoteSession, Workspace
from .timetable import Detention, Lesson, TimeSlot, TimetableDay, get_timetable, group_by_day
from .user import Child, Resource, User, get_user

__version__ = "0.7.0"

__all__ = [
    "CAS",
    "AttachmentContent",
    "AttachmentTooLarge",
    "Child",
    "Detention",
    "EntLoginError",
    "EntProvider",
    "GeoInstance",
    "Grade",
    "GradeValue",
    "GradesOverview",
    "Homework",
    "HomeworkAttachment",
    "Instance",
    "Lesson",
    "MobileToken",
    "NOTSpace",
    "Period",
    "PronoteSession",
    "QrCodeError",
    "QrCredentials",
    "Resource",
    "SubjectAverage",
    "TimeSlot",
    "TimetableDay",
    "UpNoteError",
    "User",
    "Workspace",
    "__version__",
    "attachment_file_url",
    "cas_provider",
    "decode_qrcode",
    "fetch_attachment",
    "find_instances",
    "generate_qrcode",
    "get_grades",
    "get_homework",
    "get_periods",
    "get_timetable",
    "get_user",
    "group_by_day",
    "login",
    "login_ent",
    "login_qrcode",
    "login_token",
    "new_device_uuid",
    "set_homework_done",
]
