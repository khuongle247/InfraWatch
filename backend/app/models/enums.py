import enum


class UserRoleEnum(str, enum.Enum):
    ADMIN = "ADMIN"
    CLOUD_OPERATOR = "CLOUD_OPERATOR"
    ONPREM_OPERATOR = "ONPREM_OPERATOR"
    SERVICE_OWNER = "SERVICE_OWNER"
    VIEWER = "VIEWER"


class EnvironmentTypeEnum(str, enum.Enum):
    CLOUD = "CLOUD"
    ON_PREM = "ON_PREM"


class ServiceProtocolEnum(str, enum.Enum):
    HTTP = "HTTP"
    HTTPS = "HTTPS"
    TCP = "TCP"
    GRPC = "GRPC"


class AlertStateEnum(str, enum.Enum):
    FIRING = "FIRING"
    INHIBITED = "INHIBITED"
    SUPPRESSED = "SUPPRESSED"
    RESOLVED = "RESOLVED"


class SeverityEnum(str, enum.Enum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"


class IncidentStatusEnum(str, enum.Enum):
    DETECTED = "DETECTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class IncidentEventTypeEnum(str, enum.Enum):
    CREATED = "CREATED"
    STATUS_CHANGED = "STATUS_CHANGED"
    NOTE_ADDED = "NOTE_ADDED"
    ALERT_LINKED = "ALERT_LINKED"
    REOPENED = "REOPENED"
    UPDATED = "UPDATED"