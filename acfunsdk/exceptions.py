# coding=utf-8
"""acfunsdk 异常类型与登录/404 校验装饰器。"""
from functools import wraps

__all__ = (
    'need_login',
    'not_404',
    'AcExploded',
    'NotInCar',
    'ShuiNi',
    'NiShuiA',
    'LuanJiangHua',
    'WabbyWabbo'
)


def need_login(f):
    """装饰器：检查调用对象或其 acer 已登录，否则抛出 NotInCar。"""
    @wraps(f)
    def wrapper(self, *args, **kwargs):
        acer = self if hasattr(self, 'is_logined') else getattr(self, 'acer', None)
        if getattr(acer, 'is_logined', False) is False:
            raise NotInCar("先登录啊！")
        return f(self, *args, **kwargs)
    return wrapper


def not_404(f):
    """装饰器：当对象 is_404 为真时抛出 ShuiNi。"""
    @wraps(f)
    def wrapper(self, *args, **kwargs):
        if getattr(self, 'is_404', False) is True:
            raise ShuiNi("水逆 (你想要的并不存在)")
        return f(self, *args, **kwargs)
    return wrapper


class AcExploded(ConnectionError):
    """阿禅爆炸 (今天A站挂了吗？)"""
    def __init__(self, message: str, url: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.url = url
        self.status_code = status_code


class NotInCar(PermissionError):
    """没上车 (尚未登录)"""
    def __init__(self, message: str = "先登录啊！"):
        super().__init__(message)


class ShuiNi(FileNotFoundError):
    """水逆 (404被删掉)"""
    def __init__(self, message: str = "水逆 (你想要的并不存在)", resource_id: str | None = None):
        super().__init__(message)
        self.resource_id = resource_id


class NiShuiA(PermissionError):
    """你谁啊 (非本人无权操作)"""


class LuanJiangHua(ConnectionRefusedError):
    """乱讲话 (401被服务器拒绝)"""


class WabbyWabbo(ValueError):
    """歪比巴卜 (数据格式已变更；疯狂戴夫的口头禅)"""
