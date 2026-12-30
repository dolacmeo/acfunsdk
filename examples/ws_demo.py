# coding=utf-8
"""WS 示例：直播事件流与（可选）私信客户端。"""
from __future__ import annotations

from acfunsdk import Acer


def live_demo(uid: int):
    """进入直播间并打印前几条事件。"""
    with Acer() as acer:
        live = acer.acfun.AcLiveUp(uid)
        with live.watch() as room:
            count = 0
            for event in room.events():
                print(event.kind, event.signal, event.payload)
                count += 1
                if count >= 10:
                    break


def im_demo(username: str, uid: int):
    """使用已保存的 Cookie 登录后查看私信会话与推送。"""
    with Acer(loading=username) as acer:
        with acer.acfun.AcIM() as im:
            print(im.get_sessions())
            for event in im.events():
                if event.command == 'Push.Message':
                    print(event.payload.get('text') or event.payload.get('image'))


if __name__ == '__main__':
    live_demo(378269)
    # im_demo('your_username', 39088)
