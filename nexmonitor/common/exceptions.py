"""
NexMonitor 自定义异常
"""


class NexMonitorException(Exception):
    """基础异常"""
    def __init__(self, message: str, code: int = 500):
        self.message = message
        self.code = code
        super().__init__(message)


class AgentNotRegistered(NexMonitorException):
    """Agent未注册"""
    def __init__(self, agent_key: str):
        super().__init__(f"Agent未注册: {agent_key}", 403)


class AgentOffline(NexMonitorException):
    """Agent离线"""
    def __init__(self, agent_key: str):
        super().__init__(f"Agent离线: {agent_key}", 503)


class CollectionFailed(NexMonitorException):
    """采集失败"""
    def __init__(self, target: str, detail: str = ""):
        super().__init__(f"采集失败 [{target}]: {detail}", 500)


class ConfigurationError(NexMonitorException):
    """配置错误"""
    def __init__(self, detail: str):
        super().__init__(f"配置错误: {detail}", 500)
