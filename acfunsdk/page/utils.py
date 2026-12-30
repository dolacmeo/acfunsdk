# coding=utf-8
"""页面解析通用工具：VideoItem、AcDetail 基类、B64 编解码与文本/URL 辅助函数。"""
import os
import re
import sys
import json
import time
import math as math
import httpx as httpx
import base64
import datetime
import subprocess
from uuid import uuid4
from urllib import parse
from typing import Literal as Literal
from datetime import timedelta
from bs4 import BeautifulSoup as Bs
from bs4.element import Tag as Tag
from ..source import AcSource
from ..exceptions import need_login as need_login, not_404, WabbyWabbo, AcExploded
from ..constants import (resource_type_map as resource_type_map, routes_type_map as routes_type_map,
                         type_routes_map, resource_type_str_map as resource_type_str_map)

__author__ = 'dolacmeo'


def _windows_default_player_command(url: str) -> str | None:
    """读取 Windows 对 .m3u/.m3u8/.mp4 的默认打开命令，并把 %1/%L 替换为播放地址。"""
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except ImportError:
        return None
    prog_id = None
    for ext in (".m3u", ".m3u8", ".mp4"):
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}\UserChoice",
            ) as key:
                prog_id, _ = winreg.QueryValueEx(key, "ProgId")
            if prog_id:
                break
        except OSError:
            continue
    if not prog_id:
        for ext in (".m3u", ".m3u8", ".mp4"):
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, ext) as key:
                    prog_id, _ = winreg.QueryValueEx(key, "")
                if prog_id:
                    break
            except OSError:
                continue
    if not prog_id:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command") as key:
            command, _ = winreg.QueryValueEx(key, "")
    except OSError:
        return None
    if not isinstance(command, str) or not command.strip():
        return None
    if "%1" in command:
        return command.replace("%1", url)
    if "%L" in command:
        return command.replace("%L", url)
    return f'{command} "{url}"'


def open_with_default_player(url: str):
    """用系统默认播放器/处理器打开播放地址。

    Windows 优先读取 .m3u/.m3u8/.mp4 的默认关联命令并直接启动（如 PotPlayer、VLC 等），
    读不到时退回 os.startfile(url)；macOS 使用 open；其他系统使用 xdg-open。
    通过 subprocess.Popen 启动时返回 Popen；os.startfile 无进程句柄时返回 None。
    """
    if sys.platform == "win32":
        command = _windows_default_player_command(url)
        if command:
            return subprocess.Popen(command)
        os.startfile(url)  # type: ignore[attr-defined]
        return None
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    return subprocess.Popen([opener, url])


acpage_regex = {
    "AcBangumi": [
        r"(?s)bangumiData\s*=\s*(\{.*?\});",
        r"(?s)bangumiList\s*=\s*(\{.*?\});"
    ],  # 番剧
    "AcVideo": [r"(?s)videoInfo\s*=\s*(\{.*?\});"],  # 视频稿件
    "AcArticle": [r"(?s)articleInfo\s*=\s*(\{.*?\});"],  # 文章稿件
    "AcAlbum": [r"(?s)__INITIAL_STATE__\s*=\s*(\{.*?\});"],  # 合辑
    "AcMoment": [r"(?s)__INITIAL_STATE__\s*=\s*(\{.*?\});"],  # 动态
    "AcDoodle": [r"(?s)__schema__\s*=\s*'(\{.*?\})';"],  # 涂鸦页面
    "AcUp": [],  # 用户
}


class VideoItem:
    """视频播放项：封装单个分P的播放数据、清晰度、m3u8 地址、场景与热点信息。"""
    raw_data = None

    def __init__(self, acer, video_id: int, sub_title: str, referer: str, parent):
        self.acer = acer
        self.vid = video_id
        self.sub_title = sub_title
        self.referer = referer
        self.parent = parent
        self.loading()

    def __repr__(self):
        return f"{self.parent}"

    def _get_data_from_quick_view(self) -> dict | None:
        param = {"quickViewId": "videoInfo_new", "ajaxpipe": 1}
        page_req = self.acer._request("GET", self.referer, params=param)
        if not page_req.text.endswith("/*<!-- fetch-stream -->*/"):
            raise WabbyWabbo("video quickView 响应缺少 fetch-stream 尾标")
        page_data = json.loads(page_req.text[:-25])
        v_script = match1(page_data['html'].replace(" ", ""), r"videoInfo=((?=\{)[^\s]*(?<=\}));?")
        video_data = json.loads(v_script)
        return video_data.get("currentVideoInfo")

    def _get_data_from_api(self) -> dict | None:
        param = {
            "resourceId": self.parent.resource_id,
            "resourceType": self.parent.resource_type,
            "videoId": self.vid
        }
        api_req = self.acer._request("GET", AcSource.apis['video_ksplay'], params=param)
        if api_req.status_code != 200:
            raise AcExploded(f"video_ksplay API请求失败 HTTP {api_req.status_code}", url=AcSource.apis['video_ksplay'], status_code=api_req.status_code)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"video_ksplay result={api_data.get('result')!r}")
        return api_data.get("playInfo")

    @property
    def quality(self) -> list:
        """返回可用的清晰度（transcodeInfos）列表。"""
        raw: dict = self.raw_data if isinstance(self.raw_data, dict) else {}
        value = raw.get("transcodeInfos", [])
        return value if isinstance(value, list) else []

    def m3u8_url(self, quality: int | str = 0, hevc: bool = True, only_url: bool = True) -> tuple | dict | None:
        """获取指定清晰度的 m3u8 播放地址。

        Args:
            quality: 清晰度索引或 qualityType 字符串（默认 0）。
            hevc: 是否使用 HEVC 播放流。
            only_url: True 时返回 (主地址, 备用地址列表)，否则返回清晰度数据字典。

        Returns:
            主地址与备用地址元组，或清晰度数据字典。

        Raises:
            ValueError: quality 越界或未知。
            WabbyWabbo: 缺少播放数据或解析失败。
        """
        if not isinstance(self.raw_data, dict):
            raise WabbyWabbo("缺少播放数据")
        if isinstance(quality, int):
            if quality not in range(len(self.quality)):
                raise ValueError(f"quality index 越界: {quality!r}，共 {len(self.quality)} 档")
        elif isinstance(quality, str):
            quality = quality.lower()
            q_map = {x["qualityType"]: i for i, x in enumerate(self.quality)}
            if quality not in q_map:
                raise ValueError(f"未知清晰度: {quality!r}")
            quality = q_map[quality]
        else:
            return None
        code_type = "ksPlayJsonHevc" if hevc is True else "ksPlayJson"
        raw_play = self.raw_data.get(code_type)
        if not raw_play:
            raise WabbyWabbo(f"缺少播放数据: {code_type}")
        try:
            play_data = json.loads(raw_play)
        except (TypeError, ValueError) as exc:
            raise WabbyWabbo(f"播放数据解析失败: {code_type}") from exc
        adaptation_set = play_data.get("adaptationSet") or []
        representation = adaptation_set[0].get("representation") if adaptation_set else None
        if not representation or quality >= len(representation):
            raise WabbyWabbo(f"播放数据缺少清晰度信息: {quality!r}")
        this_quality = representation[quality]
        domains = self.raw_data.get("domainInfos") or []
        if not isinstance(this_quality.get('backupUrl'), list):
            this_quality['backupUrl'] = []
        if len(domains):
            main_url = parse.urlsplit(this_quality['url'])
            this_quality['backupUrl'] = list()
            for domain in domains:
                new_url = f"{main_url.scheme}://{domain['url']}{main_url.path}?{main_url.query}"
                this_quality['backupUrl'].append(new_url)
        if only_url is True:
            return this_quality['url'], this_quality['backupUrl']
        return this_quality

    def play(self, player_path: os.PathLike | str | None = None, quality: int | str = "1080p", hevc: bool = True):
        """播放指定清晰度。

        player_path 为 None 时使用系统默认播放器（Windows 读取 .m3u/.m3u8/.mp4 默认关联命令，
        读不到时用 os.startfile；其他系统用 open/xdg-open）。传入播放器路径时调用该播放器，
        仅当文件名含 potplayer 时附带 /title 标题参数。
        返回 subprocess.Popen；使用系统默认处理器且无进程句柄时返回 None。
        """
        if player_path is not None and not os.path.exists(player_path):
            raise FileNotFoundError(str(player_path))
        adapt = self.m3u8_url(quality, hevc, False)
        if not isinstance(adapt, dict):
            raise WabbyWabbo("播放数据无效")
        if player_path is None:
            return open_with_default_player(adapt['url'])
        cmds = [str(player_path), adapt['url']]
        if "potplayer" in os.path.basename(str(player_path)).lower():
            qtype = adapt["qualityType"]
            quality_mark = f"{qtype}_HEVC" if hevc is True else qtype
            title = f"-{self.sub_title}" if len(self.sub_title) else ""
            player_title = f'"{self.parent}{title}-{quality_mark}"'.replace(" ", '')
            cmds += ["/title", emoji_cleanup(player_title)]
        return subprocess.Popen(cmds, stdout=subprocess.PIPE)

    @property
    def scenes(self) -> dict | None:
        """获取视频雪碧图（缩略图）与时间位置数据，失败或不存在返回 None。"""
        form_data = {
            "resourceId": self.parent.resource_id,
            "resourceType": self.parent.resource_type,
            "videoId": self.vid
        }
        api_req = self.acer._request("POST", AcSource.apis['video_scenes'], data=form_data)
        if api_req.status_code != 200:
            raise AcExploded(f"video_scenes API请求失败 HTTP {api_req.status_code}", url=AcSource.apis['video_scenes'], status_code=api_req.status_code)
        api_data = api_req.json()
        if api_data.get('result') != 0:
            return None
        if api_data.get("spriteVtt") is None:
            return None
        pos_data = list()
        images = list()
        sprite_data = api_data.get("spriteVtt", "").split("\n\n")[1:]
        for line in sprite_data:
            pos, img_url = line.split("\n")
            pos_s, pos_e = pos.split(" --> ")
            sprite_img, xywh = img_url.split("#xywh=")
            if sprite_img not in images:
                images.append(sprite_img)
            pos_data.append([pos_s, pos_e, xywh, images.index(sprite_img)])
        return {"sprite_images": images, "pos": pos_data}

    @property
    def hotspot(self) -> dict | None:
        """获取视频热力图分布数据，失败返回 None。"""
        form_data = {
            "resourceId": self.parent.resource_id,
            "resourceType": self.parent.resource_type
        }
        api_req = self.acer._request("POST", AcSource.apis['video_hotspot'], data=form_data)
        if api_req.status_code != 200:
            raise AcExploded(f"video_hotspot API请求失败 HTTP {api_req.status_code}", url=AcSource.apis['video_hotspot'], status_code=api_req.status_code)
        api_data = api_req.json()
        if api_data.get('result') != 0:
            return None
        return api_data.get("hotSpotDistribution")

    def loading(self):
        """从 video_ksplay API 加载当前分P的播放数据。"""
        self.raw_data = self._get_data_from_api()

    @property
    def danmaku(self) -> object:
        """返回当前分P对应的 AcDanmaku 对象。"""
        return self.acer.acfun.AcDanmaku(self.vid, self.parent)


class AcDetail:
    """内容详情基类：负责页面抓取解析、通用计数属性，以及按资源类型绑定互动方法。"""
    resource_type = None
    resource_id = None
    is_404 = False
    page_text: str | None = None
    page_obj = None
    __funcs = {
        "AcBangumi": ['get_video', 'comment', 'like', 'favorite', 'banana'],
        "AcVideo":   ['up', 'up_uid', 'up_name', 'get_video', 'comment', 'like', 'favorite', 'banana'],
        "AcArticle": ['up', 'up_uid', 'up_name', 'comment', 'like', 'favorite', 'banana'],
        "AcAlbum":   ['favorite'],
        "AcMoment":  ['up', 'up_uid', 'up_name', 'comment', 'like', 'banana'],
        "AcDoodle":  ['comment']
    }
    _msg = {
        "404": "咦？世界线变动了。看看其他内容吧~"
    }

    def __init__(self, acer, rtype: str | int, rid: str | int, data: dict | None = None):
        self.acer = acer
        self.resource_type = int(rtype)
        self.resource_id = int(rid)
        self.raw_data = {}
        self.is_404 = False
        self.page_text: str | None = None
        self.page_obj = None
        self.pagelets: list[str] = []
        if data is not None:
            self.raw_data = data
            self._bind_funcs()
        else:
            self.loading()

    def _bind_funcs(self):
        """按资源类型把内部互动方法绑定为公开方法。"""
        if self._objname in self.__funcs.keys():
            for k in self.__funcs[self._objname]:
                self.__setattr__(k, getattr(self, f"_{k}"))

    @property
    def _objname(self):
        """返回当前对象的类名（资源类型名）。"""
        return self.__class__.__name__

    @property
    def referer(self):
        """返回当前资源的详情页地址。"""
        route_name = type_routes_map[self._objname]
        return f"{AcSource.routes[route_name]}{self.resource_id}"

    @property
    def qrcode(self):
        """返回当前资源详情页的二维码图片地址。"""
        parma = {
            "content": self.referer,
            "contentType": "URL",
            "toShortUrl": False,
            "width": 100,
            "height": 100
        }
        return f"{AcSource.apis['qrcode']}?{parse.urlencode(parma)}"

    @property
    def title(self):
        """返回资源标题，由子类覆盖。"""
        return ""

    @property
    def view_count(self) -> int:
        """返回播放/浏览数。"""
        return self.raw_data.get("viewCount", 0)

    @property
    def like_count(self) -> int:
        """返回点赞数。"""
        return self.raw_data.get("likeCount", 0)

    @property
    def stow_count(self) -> int:
        """返回收藏数。"""
        return self.raw_data.get("stowCount", 0)

    @property
    def banana_count(self) -> int:
        """返回投蕉数。"""
        return self.raw_data.get("bananaCount", 0)

    @property
    def share_count(self) -> int:
        """返回分享数。"""
        return self.raw_data.get("shareCount", 0)

    @property
    def comment_count(self) -> int:
        """返回评论数。"""
        return self.raw_data.get("commentCountRealValue", 0)

    @property
    def create_time(self) -> datetime.datetime:
        """返回资源创建时间（datetime）。"""
        unix = self.raw_data.get("createTimeMillis", time.time() * 1000)
        return datetime.datetime.fromtimestamp(unix / 1000)

    def __repr__(self):
        if self.is_404:
            return f"{self._objname}([#{self.resource_id}]咦？世界线变动了。看看其他内容吧~)"
        return f"{self._objname}([#{self.resource_id}]{self.title})"

    @classmethod
    def parse_page_text(cls, objname: str, text: str) -> dict:
        """从详情页 HTML 中提取内嵌的页面数据字典。"""
        rex = acpage_regex.get(objname, [])
        if objname == "AcBangumi":
            matched = match1(text, *rex)
            if len(matched) < 2:
                raise WabbyWabbo(f"{objname} 页面解析失败")
            try:
                data = json.loads(matched[0])
                page_list = json.loads(matched[1])
            except json.JSONDecodeError as exc:
                raise WabbyWabbo(f"{objname} 页面解析失败") from exc
            if not isinstance(data, dict) or not isinstance(page_list, dict):
                raise WabbyWabbo(f"{objname} 页面解析失败")
            return dict(data=data, list=page_list)
        elif len(rex):
            matched = match1(text, *rex)
            if matched is None:
                raise WabbyWabbo(f"{objname} 页面解析失败")
            try:
                raw = json.loads(matched)
            except json.JSONDecodeError as exc:
                raise WabbyWabbo(f"{objname} 页面解析失败") from exc
            if not isinstance(raw, dict):
                raise WabbyWabbo(f"{objname} 页面解析失败")
        else:
            raw = {}
        if "ssrContext" in raw:
            raw = raw.get(type_routes_map[objname])
            if not isinstance(raw, dict):
                raise WabbyWabbo(f"{objname} 页面解析失败")
        return raw

    def loading(self):
        """请求详情页并解析页面数据，标记 404 并绑定互动方法。"""
        req = self.acer._request("GET", self.referer)
        self.is_404 = req.status_code // 100 != 2
        if self.is_404:
            return False
        self.page_text = req.text
        self.page_obj = Bs(req.text, 'lxml')
        self.pagelets = get_page_pagelets(self.page_obj)
        self.raw_data = self.parse_page_text(self._objname, req.text)
        self._bind_funcs()
        self.loading_more()

    def loading_more(self):
        """加载更多页面数据，由子类覆盖。"""
        pass

    def _ensure_loaded(self):
        """页面数据尚未加载（如 data 预填构造）时，按需补拉一次完整页面。"""
        if self.page_text is None and not self.is_404:
            self.loading()

    def save_all(self, force: bool = False):
        """调用 saver 保存当前资源；未配置保存目录时抛 RuntimeError。"""
        saver = getattr(self.acer, 'saver', None)
        if saver is None:
            raise RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")
        job = saver.get_saver(self)
        if job is None:
            from ..saver.errors import SaverError
            raise SaverError(f"不支持保存的资源类型: {self.__class__.__name__}")
        return job.save_all(force=force)

    @property
    @not_404
    def _up_uid(self):
        """返回资源 UP 主的用户 ID。"""
        user = self.raw_data.get('user') or {}
        return user.get("id") if isinstance(user, dict) else None

    @property
    @not_404
    def _up_name(self):
        """返回资源 UP 主的用户名。"""
        user = self.raw_data.get('user') or {}
        return user.get("name", "") if isinstance(user, dict) else ""

    @not_404
    def _up(self):
        """返回资源 UP 主的 AcUp 对象（按 uid 缓存，避免重复请求 userInfo）。"""
        uid = self._up_uid
        cached = getattr(self, '_up_cache', None)
        if cached is None or getattr(cached, 'uid', None) != uid:
            self._up_cache = self.acer.acfun.AcUp(uid)
        return self._up_cache

    @not_404
    def _get_video(self, video_id: int, sub_title: str, referer: str):
        """获取指定分P的 VideoItem。"""
        return VideoItem(self.acer, video_id, sub_title, referer, self)

    @not_404
    def _comment(self) -> object:
        """返回当前资源的 AcComment 对象（复用 self 作为 main，避免重复请求页面）。"""
        return self.acer.acfun.AcComment(self.resource_type, self.resource_id, main=self)

    @not_404
    def _like(self, on_off: bool):
        """对当前资源点赞或取消点赞。"""
        if on_off is True:
            return self.acer.like_add(self.resource_type, self.resource_id)
        return self.acer.like_delete(self.resource_type, self.resource_id)

    @not_404
    @need_login
    def _favorite(self, on_off: bool):
        """收藏或取消收藏当前资源。"""
        if on_off is True:
            return self.acer.favourite.add(self.resource_type, self.resource_id)
        return self.acer.favourite.cancel(self.resource_type, self.resource_id)

    @not_404
    def _banana(self, count: int):
        """给当前资源投蕉（数量须在 1～5 之间）。"""
        if not (1 <= count <= 5):
            raise ValueError(f"投蕉数量须在 1～5 之间: {count!r}")
        return self.acer.throw_banana(self.resource_type, self.resource_id, count)

    @not_404
    def report(self, crime: str, proof: str, description: str):
        """举报当前资源（crime 为举报类型编号，proof 为证据，description 为描述）。"""
        uid = self._up_uid
        if uid is None:
            uid = 0
        return self.acer.acfun.AcReport.submit(
            self.referer, self.resource_type, self.resource_id, uid,
            crime, proof, description)


class B64s:
    """带字符表偏移的 Base64 编解码器（用于 AcFun Cookie 混淆）。"""
    STANDARD = b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
    EN_TRANS = STANDARD
    DE_TRANS = STANDARD

    def __init__(self, s: bytes | bytearray, n: int | None = None):
        self.raw = s
        if isinstance(n, int):
            n = n % 64
            new = self.STANDARD[n:] + self.STANDARD[:n]
            self.EN_TRANS = bytes.maketrans(self.STANDARD, new)
            self.DE_TRANS = bytes.maketrans(new, self.STANDARD)

    def b64encode(self):
        """返回偏移编码后的 Base64 字节串。"""
        return base64.standard_b64encode(self.raw).translate(self.EN_TRANS)

    def b64decode(self):
        """解码偏移编码的 Base64 字节串。"""
        return base64.b64decode(self.raw.translate(self.DE_TRANS))


def sizeof_fmt(num, suffix="B") -> str:
    """把字节数格式化为带单位的可读字符串（如 1.0 KiB）。"""
    for unit in ["", "Ki", "Mi", "Gi", "Ti", "Pi", "Ei", "Zi"]:
        if abs(num) < 1024.0:
            return f"{num:3.1f} {unit}{suffix}"
        num /= 1024.0
    return f"{num:.1f} Yi{suffix}"


def match_info(text) -> dict | None:
    """从视频卡片 title 属性文本中解析标题、UP 主、发布时间、播放与评论数。"""
    rex = re.compile(r"(?P<title>.*)\r"
                     r"UP:(?P<up>.*)\r"
                     r"发布于(?P<createTime>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})"
                     r"\xa0/\xa0点击:(?P<viewCount>\d+)"
                     r"\xa0/\xa0评论:(?P<commentCount>\d+)")
    result = rex.fullmatch(text)
    if result is None:
        return None
    return result.groupdict()


def match1(text, *patterns):
    """Scans through a string for substrings matched some patterns (first-subgroups only).

    Args:
        text: A string to be scanned.
        patterns: Arbitrary number of regex patterns.

    Returns:
        When only one pattern is given, returns a string (None if no match found).
        When more than one pattern are given, returns a list of strings ([] if no match found).
    """

    if len(patterns) == 1:
        pattern = patterns[0]
        match = re.search(pattern, text)
        if match:
            return match.group(1)
        else:
            return None
    else:
        ret = []
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                ret.append(match.group(1))
        return ret


def matchall(text, patterns):
    """Scans through a string for substrings matched some patterns.

    Args:
        text: A string to be scanned.
        patterns: a list of regex pattern.

    Returns:
        a list if matched. empty if not.
    """

    ret = []
    for pattern in patterns:
        match = re.findall(pattern, text)
        ret += match

    return ret


def emoji_cleanup(text) -> str:
    """移除字符串中的 Emoji 字符。"""
    # Ref: https://gist.github.com/Alex-Just/e86110836f3f93fe7932290526529cd1#gistcomment-3208085
    # Ref: https://en.wikipedia.org/wiki/Unicode_block
    EMOJI_PATTERN = re.compile(
        "(["
        "\U0001F1E0-\U0001F1FF"  # flags (iOS)
        "\U0001F300-\U0001F5FF"  # symbols & pictographs
        "\U0001F600-\U0001F64F"  # emoticons
        "\U0001F680-\U0001F6FF"  # transport & map symbols
        "\U0001F700-\U0001F77F"  # alchemical symbols
        "\U0001F780-\U0001F7FF"  # Geometric Shapes Extended
        "\U0001F800-\U0001F8FF"  # Supplemental Arrows-C
        "\U0001F900-\U0001F9FF"  # Supplemental Symbols and Pictographs
        "\U0001FA00-\U0001FA6F"  # Chess Symbols
        "\U0001FA70-\U0001FAFF"  # Symbols and Pictographs Extended-A
        "\U00002702-\U000027B0"  # Dingbats
        "])"
    )
    text = re.sub(EMOJI_PATTERN, r'', text)
    return text


def rate_sleep(acer, default: float):
    """按 Acer.interval 配置休眠；未配置时使用 default 秒，0 表示不等待。"""
    sleep_fn = getattr(acer, "_sleep", None)
    if callable(sleep_fn):
        sleep_fn(default)
        return
    interval = getattr(acer, "interval", None)
    if interval is None:
        interval = default
    if interval and interval > 0:
        time.sleep(interval)


def image_uploader(client, image_data: bytes, ext: str = 'jpeg') -> str:
    """上传图片字节数据到 AcFun 图床并返回图片 URL。"""
    token_req = client.post(AcSource.apis['image_upload_gettoken'], data=dict(fileName=uuid4().hex.upper() + f'.{ext}'))
    if token_req.status_code != 200:
        raise AcExploded(f"image_upload_gettoken API请求失败 HTTP {token_req.status_code}", url=AcSource.apis['image_upload_gettoken'], status_code=token_req.status_code)
    token_data = token_req.json()
    if token_data.get("result") != 0:
        raise WabbyWabbo(f"image_upload_gettoken result={token_data.get('result')!r}")
    resume_req = client.get(AcSource.apis['image_upload_resume'], params=dict(upload_token=token_data['info']['token']))
    if resume_req.status_code != 200:
        raise AcExploded(f"image_upload_resume API请求失败 HTTP {resume_req.status_code}", url=AcSource.apis['image_upload_resume'], status_code=resume_req.status_code)
    resume_data = resume_req.json()
    if resume_data.get("result") != 1:
        raise WabbyWabbo(f"image_upload_resume result={resume_data.get('result')!r}")
    fragment_req = client.post(AcSource.apis['image_upload_fragment'], data=image_data,
                               params=dict(upload_token=token_data['info']['token'], fragment_id=0),
                               headers={"Content-Type": "application/octet-stream"})
    if fragment_req.status_code != 200:
        raise AcExploded(f"image_upload_fragment API请求失败 HTTP {fragment_req.status_code}", url=AcSource.apis['image_upload_fragment'], status_code=fragment_req.status_code)
    fragment_data = fragment_req.json()
    if fragment_data.get("result") != 1:
        raise WabbyWabbo(f"image_upload_fragment result={fragment_data.get('result')!r}")
    complete_req = client.post(AcSource.apis['image_upload_complete'],
                               params=dict(upload_token=token_data['info']['token'], fragment_count=1))
    if complete_req.status_code != 200:
        raise AcExploded(f"image_upload_complete API请求失败 HTTP {complete_req.status_code}", url=AcSource.apis['image_upload_complete'], status_code=complete_req.status_code)
    complete_data = complete_req.json()
    if complete_data.get("result") != 1:
        raise WabbyWabbo(f"image_upload_complete result={complete_data.get('result')!r}")
    result_req = client.post(AcSource.apis['image_upload_geturl'], data=dict(token=token_data['info']['token']))
    if result_req.status_code != 200:
        raise AcExploded(f"image_upload_geturl API请求失败 HTTP {result_req.status_code}", url=AcSource.apis['image_upload_geturl'], status_code=result_req.status_code)
    result_data = result_req.json()
    if result_data.get("result") != 0:
        raise WabbyWabbo(f"image_upload_geturl result={result_data.get('result')!r}")
    return result_data.get('url')


def limit_string(s, n) -> str:
    """截断字符串到 n 个字符以内（达到长度时以 ... 结尾）。"""
    s = s[:n]
    if len(s) == n:
        s = s[:-2] + "..."
    return s


def thin_string(_string: str, no_break: bool = False) -> str:
    """压缩空白与换行；no_break=False 时用 ↲ 连接多行。"""
    final_str = list()
    for line in _string.replace('\r', '').split('\n'):
        new_line = ' '.join(line.split()).strip()
        if len(new_line):
            final_str.append(new_line)
    if no_break is True:
        return " ".join(final_str)
    return " ↲ ".join(final_str)


def warp_mix_chars(_string: str, lens: int = 40, border: tuple | None = None) -> str | list:
    """按显示宽度（中文计 2）折行，可加边框字符，返回行列表。"""
    output = list()
    tmp_string = ""
    tmp_count = 0
    for _char in _string:
        char_count = 2 if '\u4e00' <= _char <= '\u9fcc' else 1
        if tmp_count + char_count > lens:
            tmp_string += ' ' * (lens - tmp_count)
            output.append(tmp_string)
            tmp_string = ""
            tmp_count = 0
        tmp_string += _char
        tmp_count += char_count
    if tmp_count != 0:
        tmp_string += ' ' * (lens - tmp_count)
        output.append(tmp_string)
    if isinstance(border, tuple) and len(border) == 2:
        output = [f"{border[0]}{x}{border[1]}" for x in output]
    return output


def ms2time(ms: int) -> str:
    """把毫秒时间戳转换为 HH:MM:SS 形式的字符串。"""
    d = timedelta(milliseconds=ms)
    return str(d).split('.')[0]


def get_page_pagelets(page_obj) -> list:
    """提取页面中 pagelet_* 元素 id 列表，存在时追加 footer。"""
    data = list()
    for item in page_obj.select("[id^=pagelet_]"):
        data.append(item.attrs['id'])
    if len(data):
        data.append('footer')
    return data


def url_complete(url) -> str:
    """补全 URL：// 开头补 https:，相对路径补主站域名。"""
    if isinstance(url, str):
        if url.startswith('//'):
            url = f"https:{url}"
        elif not url.startswith('http'):
            url = f"{AcSource.routes['index']}{url}"
    return url


def get_dict_value_in_path(data: dict, path: str | list, default=None):
    """按点分路径或列表路径从嵌套字典中取值，缺失返回 default。"""
    if isinstance(path, str):
        path = path.split('.')
    inside = data
    for i, x in enumerate(path):
        v = default if i == len(path) - 1 else {}
        inside = inside.get(x, v)
    return inside
