from enum import Enum


class UserRole(str, Enum):
    ADMIN = "ADMIN"
    CLOUD_OPERATOR = "CLOUD_OPERATOR"
    ONPREM_OPERATOR = "ONPREM_OPERATOR"
    SERVICE_OWNER = "SERVICE_OWNER"
    VIEWER = "VIEWER"


class EnvironmentType(str, Enum):
    CLOUD = "CLOUD"
    ON_PREM = "ON_PREM"


class ServiceProtocol(str, Enum):
    HTTP = "HTTP"
    HTTPS = "HTTPS"
    TCP = "TCP"
    GRPC = "GRPC"


class AlertState(str, Enum):
    FIRING = "FIRING"
    INHIBITED = "INHIBITED"
    SUPPRESSED = "SUPPRESSED"
    RESOLVED = "RESOLVED"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"


class IncidentStatus(str, Enum):
    DETECTED = "DETECTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class IncidentEventType(str, Enum):
    CREATED = "CREATED"
    STATUS_CHANGED = "STATUS_CHANGED"
    NOTE_ADDED = "NOTE_ADDED"
    ALERT_LINKED = "ALERT_LINKED"
    REOPENED = "REOPENED"
    UPDATED = "UPDATED"


class NotificationChannelType(str, Enum):
    TELEGRAM = "TELEGRAM"
    EMAIL = "EMAIL"
    WEBHOOK = "WEBHOOK"
    SLACK = "SLACK"

class NodeStatus(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    UNKNOWN = "UNKNOWN"


class ContainerStatus(str, Enum):
    RUNNING = "RUNNING"
    EXITED = "EXITED"
    PAUSED = "PAUSED"
    RESTARTING = "RESTARTING"
    DEAD = "DEAD"
    UNKNOWN = "UNKNOWN"


class ServiceStatus(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    DEGRADED = "DEGRADED"
    UNKNOWN = "UNKNOWN"


class HealthStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNHEALTHY = "UNHEALTHY"
