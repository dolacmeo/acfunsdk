# coding=utf-8
"""直播（AcLive）、直播项（LiveItem）与主播（AcLiveUp）对象。"""
from __future__ import annotations

from .utils import os, json, time, subprocess, parse
from .utils import AcSource, need_login, emoji_cleanup, rate_sleep, open_with_default_player
from ..exceptions import AcExploded, WabbyWabbo

__author__ = 'dolacmeo'


class AcLive:
    """直播首页：获取直播列表与直播间对象。"""
    last_update = None

    def __init__(self, acer):
        self.acer = acer
        self.last_update = None
        self.raw_data = {}
        self._get_list()

    @property
    def referer(self):
        """直播首页地址。"""
        return f"{AcSource.routes['live_index']}"

    def __repr__(self):
        return "AcLive(直播 - AcFun弹幕视频网)"

    def _get_list(self):
        if self.last_update is None or time.time() - self.last_update >= 60:
            api_req = self.acer._request("GET", AcSource.apis['live_list'])
            self.raw_data = api_req.json()
            self.last_update = time.time()

    def list(self, obj: bool = False) -> list | None:
        """返回直播列表；obj=True 时返回 AcLiveUp 对象列表。"""
        self._get_list()
        if obj is False:
            return self.raw_data.get("liveList")
        lives = list()
        for x in self.raw_data.get('liveList', []):
            lives.append(AcLiveUp(self.acer, x.get('authorId'), x))
        return lives

    def get(self, uid: int | str):
        """按主播 uid 创建 AcLiveUp 对象。"""
        return AcLiveUp(self.acer, uid)


class LiveItem:
    """单个直播间播放信息：开播状态、标题、开播时间、m3u8 地址与播放。"""
    raw_data = None
    is_open = False
    liveId = None
    enterRoomAttach = None

    def __init__(self, acer, uid: int, parent):
        self.acer = acer
        self.uid = uid
        self.parent = parent
        self.raw_data = None
        self.is_open = False
        self.liveId = None
        self.enterRoomAttach = None
        self.availableTickets: list = []
        self.representation: list = []
        self.loading()

    def loading(self):
        """拉取直播播放数据，记录开播状态、直播 ID 与清晰度列表。"""
        form_data = {"authorId": self.uid, "pullStreamType": "FLV"}
        api_data = self.parent._api_action('live_play', form_data)
        if api_data.get('result') == 129004:
            self.is_open = False
            return False
        elif api_data.get('result') != 1:
            return False
        self.is_open = True
        self.raw_data = api_data['data']
        self.liveId = api_data['data'].get("liveId")
        self.availableTickets = api_data['data'].get("availableTickets", [])
        self.enterRoomAttach = api_data['data'].get("enterRoomAttach")
        api_data = api_data.get('data', {}).get('videoPlayRes', "")
        live_data = json.loads(api_data).get('liveAdaptiveManifest', [])[0]
        self.representation = live_data.get('adaptationSet', {}).get('representation', {})

    @property
    def title(self):
        """直播间标题，未开播返回提示文本。"""
        if self.is_open is False:
            return "当前主播未开播"
        return self.raw_data.get("caption")

    @property
    def start_time(self):
        """开播时间字符串，未开播返回占位符。"""
        if self.is_open is False:
            return "????????"
        create_time = self.raw_data.get('liveStartTime', 0) // 1000
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(create_time))

    def m3u8_url(self, quality: int | str = -1, only_url: bool = True):
        """获取指定清晰度的直播 m3u8 地址或完整清晰度数据（quality=-1 为默认清晰度）。"""
        if self.is_open is not True:
            raise RuntimeError("直播未开启或当前不可播放")
        if quality == -1:
            for x in self.representation:
                if x['defaultSelect'] is True:
                    if only_url is True:
                        return x['url']
                    return x
        elif isinstance(quality, int) and quality in range(len(self.representation)):
            if only_url is True:
                return self.representation[quality]['url']
            return self.representation[quality]

    def play(self, player_path: os.PathLike | str | None = None, quality: int | str = -1):
        """播放直播。

        player_path 为 None 时使用系统默认播放器（Windows 读取 .m3u/.m3u8/.mp4 默认关联命令，
        读不到时用 os.startfile；其他系统用 open/xdg-open）。传入播放器路径时调用该播放器，
        仅当文件名含 potplayer 时附带 /title 标题参数。
        返回 subprocess.Popen；使用系统默认处理器且无进程句柄时返回 None。
        """
        if self.is_open is not True:
            raise RuntimeError("直播未开启或当前不可播放")
        if player_path is not None and not os.path.exists(player_path):
            raise FileNotFoundError(str(player_path))
        adapt = self.m3u8_url(quality, False)
        if adapt is None:
            raise ValueError(f"无效清晰度: {quality!r}")
        if player_path is None:
            return open_with_default_player(adapt['url'])
        cmds = [str(player_path), adapt['url']]
        if "potplayer" in os.path.basename(str(player_path)).lower():
            player_title = f'"{self.start_time}|{self.parent}{self.title}-{adapt["name"]}"'.replace(" ", '')
            cmds += ["/title", emoji_cleanup(player_title)]
        return subprocess.Popen(cmds, stdout=subprocess.PIPE)


class AcLiveUp:
    """直播间/主播对象：直播间信息、视频投稿、弹幕互动、礼物与举报。"""
    uid = None
    is_404 = False
    live = None

    def __init__(self, acer, uid: int | str, data: dict | None = None):
        self.acer = acer
        self.uid = uid
        self.raw_data = {}
        self.report_data: dict = {}
        self.live = None
        self.is_404 = False
        self._prefilled = data is not None
        self._acup = None
        if data is not None:
            self.raw_data = data
        else:
            self.loading()

    @property
    def AcUp(self):
        """主播的 AcUp 对象（惰性加载；首次访问时请求 userInfo 并同步 is_404）。"""
        if self._acup is None:
            self._acup = self.acer.acfun.AcUp(self.uid)
            self.is_404 = self._acup.is_404
        return self._acup

    @property
    def referer(self):
        """直播间页面地址。"""
        return f"{AcSource.routes['live']}{self.uid}"

    @property
    def qrcode(self):
        """直播间页面二维码图片地址。"""
        parma = {
            "content": self.referer,
            "contentType": "URL",
            "toShortUrl": False,
            "width": 100,
            "height": 100
        }
        return f"{AcSource.apis['qrcode']}?{parse.urlencode(parma)}"

    @property
    def mobile_url(self):
        """直播间移动端分享地址。"""
        return f"{AcSource.routes['share_live']}{self.uid}"

    @property
    def mobile_qrcode(self):
        """直播间移动端分享二维码图片地址。"""
        parma = {
            "content": self.mobile_url,
            "contentType": "URL",
            "toShortUrl": False,
            "width": 100,
            "height": 100
        }
        return f"{AcSource.apis['qrcode']}?{parse.urlencode(parma)}"

    @property
    def title(self):
        """直播间标题，未开播返回“未开播”。

        通过 data 预填（如 AcLive.list(obj=True)）且未加载直播状态时，
        返回已预填的标题；加载过但未开播时返回“未开播”。
        """
        if self.live is None:
            if self._prefilled:
                return self.raw_data.get('title') or "未开播"
            return "未开播"
        if self.live.is_open is False:
            return "未开播"
        return self.raw_data.get('title', '')

    @property
    def cover(self):
        """直播间封面图地址。"""
        urls = self.raw_data.get("coverUrls", [])
        if len(urls):
            return urls[0]
        return None

    @property
    def username(self):
        """主播用户名。"""
        return self.raw_data.get('user', {}).get('name', '')

    def up(self):
        """返回主播的 AcUp 对象（复用惰性加载的 AcUp）。"""
        return self.AcUp

    def __repr__(self):
        return f"AcLive(#{self.uid} {self.title} @{self.username})".encode(errors='replace').decode()

    def loading(self):
        """加载直播间信息，按开播状态创建 LiveItem，登录时获取举报选项。"""
        param = {"authorId": self.uid}
        api_req = self.acer._request("GET", AcSource.apis['live_info'], params=param)
        if api_req.status_code != 200:
            raise AcExploded(f"live_info API请求失败 HTTP {api_req.status_code}",
                             url=AcSource.apis['live_info'], status_code=api_req.status_code)
        self.raw_data = api_req.json()
        if self.past_time > -1:
            self.live = LiveItem(self.acer, self.uid, self)
        if self.acer.is_logined:
            self.report_data['host'] = self._get_report_data('liveStream')
            self.report_data['audience'] = self._get_report_data('liveStreamAudience')

    def save_all(self, force: bool = False):
        """调用 saver 保存当前直播间数据；未配置保存目录时抛 RuntimeError。"""
        saver = getattr(self.acer, 'saver', None)
        if saver is None:
            raise RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")
        job = saver.get_saver(self)
        if job is None:
            from ..saver.errors import SaverError
            raise SaverError(f"不支持保存的资源类型: {self.__class__.__name__}")
        return job.save_all(force=force)

    @property
    def past_time(self):
        """返回距离直播间创建时间的毫秒数，无创建时间返回 -1。"""
        if "createTime" not in self.raw_data:
            return -1
        return (time.time_ns() // pow(10, 6)) - self.raw_data.get("createTime", 0)

    def contents(self, obj: bool = False):
        """获取主播投稿视频；obj=True 时返回 AcVideo 列表。"""
        param = {"authorId": self.uid}
        api_req = self.acer._request("GET", AcSource.apis['live_up_contents'], params=param)
        api_data = api_req.json()
        if obj is False:
            return api_data
        return [self.acer.acfun.AcVideo(i.get('dougaId')) for i in api_data.get('contributeList', {}).get('feed', [])]

    def _api_action(self, api_name: str, form_data: dict):
        param = {
            "subBiz": "mainApp",
            "kpn": "ACFUN_APP",
            "kpf": "PC_WEB",
            "userId": self.acer.uid,
            "did": self.acer.did,
        }
        param = self.acer.update_token(param)
        api_req = self.acer._request("POST", AcSource.apis[api_name], params=param, data=form_data,
                                        headers={'referer': f"{AcSource.routes['live_index']}"})
        return api_req.json()

    def my_balance(self):
        """获取当前账号的 AC 币与香蕉余额字典。"""
        api_data = self._api_action('live_balance', {"visitorId": self.uid})
        values = api_data.get("data", {}).get("payWalletTypeToBalance", {})
        return {"acb": values.get('1', 0), "banana": values.get('2', 0)}

    def medal_info(self):
        """获取当前直播间的粉丝勋章信息。"""
        api_req = self.acer._request("POST", AcSource.apis['live_medal'], params={"uperId": self.uid})
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"live_medal result={api_data.get('result')!r}")
        return api_data

    def push_danmaku(self, content: str):
        """向直播间发送弹幕，成功返回 True。"""
        if self.live is None or self.live.is_open is False:
            return False
        form_data = {
            "visitorId": self.uid,
            "liveId": self.live.liveId,
            "content": content
        }
        api_data = self._api_action('live_danmaku', form_data)
        return api_data.get('result') == 1

    def like(self, times: int, max_retry: int = 10):
        """为直播间点赞指定次数（失败重试 max_retry 次），全部成功返回 True。"""
        if self.live is None or self.live.is_open is False:
            return False
        form_data = {
            "visitorId": self.uid,
            "liveId": self.live.liveId,
            "count": 1,
            "durationMs": 800
        }
        retry = 0
        while times > 0 and retry <= max_retry:
            api_data = self._api_action('live_like', form_data)
            if api_data.get('result') == 1 and api_data.get('data', {}).get('count') == 1:
                times -= 1
            else:
                retry += 1
            rate_sleep(self.acer, 1)
        return times <= 0

    def watch(self, *, on_event=None, filters=None, auto_reconnect: bool = True, log_path=None,
              gift_provider=None, request_timeout: float = 10.0, max_queue_size: int = 0,
              origin: str | None = None, ws_links: list[str] | None = None,
              user_agent: str | None = None, cookie: str | None = None):
        """观看直播：创建 AcLiveRoom 会话，供 with/start 进入直播间接收实时事件。"""
        from ..ws._adapters import AcerCredentialAdapter, LiveRoomAdapter
        from ..ws.live import AcLiveRoom
        if self.live is None and getattr(self, '_prefilled', False):
            self.loading()
        if self.live is None or not self.live.is_open:
            raise RuntimeError("直播未开启")
        adapter = LiveRoomAdapter(self)
        room = AcLiveRoom(
            self.acer, ws_links=ws_links,
            auth_provider=AcerCredentialAdapter(self.acer),
            room_provider=adapter,
            gift_provider=gift_provider or adapter,
            on_event=on_event, filters=filters, auto_reconnect=auto_reconnect,
            log_path=log_path, request_timeout=request_timeout, max_queue_size=max_queue_size,
            origin=origin, user_agent=user_agent, cookie=cookie,
        )
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(room)
        return room

    def gift_list(self):
        """获取直播间可送礼物字典（键为礼物 ID）。"""
        if self.live is None or self.live.is_open is False:
            return False
        form_data = {
            "visitorId": self.uid,
            "liveId": self.live.liveId,
        }
        api_data = self._api_action('live_gift_list', form_data)
        data = api_data.get('data') or {}
        gifts = dict()
        for gift in data.get('giftList', []) or []:
            gifts.update({f"{gift['giftId']}": gift})
        ext_gift = (data.get('externalDisplayGift') or {}).get('giftList', []) or []
        if len(ext_gift):
            ext_gift = ext_gift[0]
            ext_gift.update({"tipsDelayTime": data.get('externalDisplayGiftTipsDelayTime', 0)})
            gifts.update({f"{ext_gift['giftId']}": ext_gift})
        return gifts

    def send_gift(self, gift_id: int, size: int, times: int = 1, max_retry: int = 10):
        """向直播间赠送礼物（校验礼物、数量与余额），成功返回 True。"""
        if self.live is None or self.live.is_open is False:
            return False
        gift_data = self.gift_list()
        # 判断礼物类型是否存在
        if f"{gift_id}" not in gift_data:
            return False
        this_gift = gift_data.get(f"{gift_id}", {})
        # 判断礼物数量是否正确
        if size not in (this_gift.get("allowBatchSendSizeList") or []):
            return False
        # 判断余额是否充足
        gift_type = this_gift.get("payWalletType", 0)
        gift_type_name = {1: 'acb', 2: 'banana'}.get(gift_type)
        if gift_type_name is None:
            return False
        gift_price = this_gift.get("giftPrice") or 0
        total_price = gift_price * size * times
        balance = self.my_balance()
        if balance.get(gift_type_name, 0) < total_price:
            return False
        combo_id = f"{gift_id}_{gift_id}_{time.time():.0f}000"
        form_data = {
            "visitorId": self.uid,
            "liveId": self.live.liveId,
            "giftId": gift_id,
            "batchSize": size,
            "comboKey": combo_id
        }
        retry = 0
        while times > 0 and retry <= max_retry:
            api_data = self._api_action('live_send_gift', form_data)
            if api_data.get('result') == 1:
                times -= 1
            else:
                retry += 1
            rate_sleep(self.acer, 0.1)
        return times <= 0

    @need_login
    def _get_report_data(self, sub_biz: str):
        if sub_biz not in ('liveStream', 'liveStreamAudience'):
            raise ValueError(f"sub_biz 必须是 liveStream / liveStreamAudience: {sub_biz!r}")
        api_name = {
            'liveStream': "live_report_h0",
            'liveStreamAudience': "live_report_a0"
        }
        data = {
            "subBiz": sub_biz,
            "kpn": "ACFUN_APP",
            "kpf": "PC_WEB",
            "appver": "1.0.0",
            "userId": self.acer.uid,
            "did": self.acer.did,
        }
        data = self.acer.update_token(data)
        api_req = self.acer._request("POST", AcSource.apis[api_name[sub_biz]], params=data, json=data)
        api_data = api_req.json()
        if api_data.get("result") != 1:
            raise WabbyWabbo(f"live_report config result={api_data.get('result')!r}")
        config = json.loads(api_data.get('json'))
        options = list()
        for x in config['config']['props']['children']:
            text = x['label']
            key = x['output']
            option_id = api_data['reportCodeMap'][key]
            options.append({'id': option_id, 'key': key, 'text': text})
        return options

    def _report_req(self, sub_biz: str, code: int, reason: str | None = None):
        api_name = {
            'liveStream': "live_report_h1",
            'liveStreamAudience': "live_report_a1"
        }
        data = {
            "reportCode": code,
            "reportedObject": f"{self.uid}",
            "extra": "{\"report_time\":" + str(self.past_time) + "}"
        }
        if isinstance(reason, str):
            data['reportReason'] = {"reason": reason}
        param = {
            "subBiz": sub_biz,
            "kpn": "ACFUN_APP",
            "kpf": "PC_WEB",
            "appver": "1.0.0",
            "userId": self.acer.uid,
            "did": self.acer.did,
        }
        api_req = self.acer._request("POST", AcSource.apis[api_name[sub_biz]], params=param, json=data)
        api_data = api_req.json()
        return api_data

    @need_login
    def report_host(self, code: int, reason: str | None = None):
        """举报主播（code 须在主播举报码表内）。"""
        codes = [i['id'] for i in self.report_data['host']]
        if code not in codes:
            raise ValueError(f"code 不在主播举报码表内: {code!r}")
        return self._report_req('liveStream', code, reason)

    @need_login
    def report_audience(self, code: int, reason: str | None = None):
        """举报直播间观众（code 须在观众举报码表内）。"""
        codes = [i['id'] for i in self.report_data['audience']]
        if code not in codes:
            raise ValueError(f"code 不在观众举报码表内: {code!r}")
        return self._report_req('liveStreamAudience', code, reason)
