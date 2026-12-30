# coding=utf-8
"""AcFun App 接口客户端（匿名只读 P0/P1 + 登录态只读查询 P2）。"""
from __future__ import annotations

import time
import uuid
from typing import Any, Iterable

from ..exceptions import AcExploded, WabbyWabbo, need_login
from ..page.danmaku import AcDanmaku
from ..page.video import AcVideo
from ..source import AcSource

__author__ = 'dolacmeo'

APP_VERSION = '7.11.0.1334'


class AcApp:
    """AcFun App 接口入口，通过 ``acer.app`` 访问。

    封装匿名只读 P0/P1 与登录态只读查询（P2）；方法默认返回接口原始 JSON（dict/list），
    ``video()`` / ``danmaku()`` 复用现有 AcVideo / AcDanmaku。请求自动附带 App 公共 query 与
    headers；不处理 App ``sign`` 签名，钱包与 ``comment/list`` 等接口可能返回 ``105001``。
    """

    def __init__(self, acer):
        self.acer = acer
        self._fallback_udid = str(uuid.uuid4())
        self._random_id = str(uuid.uuid4())
        self._did_tag = uuid.uuid4().hex

    @property
    def base_url(self) -> str:
        """App API 基础地址（api-new.app.acfun.cn）。"""
        return f"https://{AcSource.domains['app_api']}"

    def _common_query(self) -> dict[str, Any]:
        return {
            'product': 'ACFUN_APP',
            'socName': 'Qualcomm Snapdragon 855',
            'boardPlatform': 'cepheus',
            'appMode': 0,
            'app_version': APP_VERSION,
            'sys_name': 'android',
            'sys_version': '11',
            'market': 'oppo',
        }

    def _access_token(self) -> str | None:
        tokens = getattr(self.acer, 'tokens', None) or {}
        for key in ('access_token', 'api_at'):
            value = tokens.get(key)
            if value:
                return str(value)
        for key in ('old_token', 'token', 'acfun.midground.api.at'):
            for cookie in self.acer.client.cookies.jar:
                if cookie.name == key and cookie.value:
                    return str(cookie.value)
        return None

    def _headers(self, *, form: bool = False) -> dict[str, str]:
        headers = {
            'User-Agent': f'acvideo core/{APP_VERSION}(Xiaomi;MI 9;11)',
            'udid': str(self.acer.did or self._fallback_udid),
            'random_id': self._random_id,
            'did_tag': self._did_tag,
            'random': str(uuid.uuid4()),
            'uuid': str(uuid.uuid4()),
            'requestTime': time.strftime('%Y-%m-%d %H:%M:%S.000'),
            'resolution': '1080x2340',
            'mod': 'Xiaomi(MI 9)',
            'market': 'oppo',
            'deviceType': '1',
            'appVersion': APP_VERSION,
            'productId': '2000',
            'language': 'zh-cn',
            'isp': 'UNKNOWN',
            'net': 'WIFI',
            'acPlatform': 'ANDROID_PHONE',
        }
        if form:
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        if getattr(self.acer, 'is_logined', False):
            uid = getattr(self.acer, 'uid', None)
            if uid is not None:
                headers['uid'] = str(uid)
            token = self._access_token()
            if token:
                headers['access_token'] = token
        return headers

    @staticmethod
    def _query(params: dict[str, Any] | None) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in (params or {}).items():
            if value is None:
                continue
            if isinstance(value, bool):
                result[key] = 'true' if value else 'false'
            else:
                result[key] = value
        return result

    @staticmethod
    def _form(data: dict[str, Any] | None) -> dict[str, Any] | None:
        if data is None:
            return None
        result: dict[str, Any] = {}
        for key, value in data.items():
            if value is None:
                continue
            if isinstance(value, (list, tuple)):
                result[key] = [
                    'true' if item is True else 'false' if item is False else item
                    for item in value if item is not None
                ]
            elif isinstance(value, bool):
                result[key] = 'true' if value else 'false'
            else:
                result[key] = value
        return result

    def _request(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                 data: dict[str, Any] | None = None, check: bool = True) -> Any:
        query = self._common_query()
        query.update(self._query(params))
        form = self._form(data)
        url = self.base_url + path
        kwargs: dict[str, Any] = {'params': query, 'headers': self._headers(form=form is not None)}
        if method.upper() == 'POST' and form is not None:
            kwargs['data'] = form
        resp = self.acer._request(method, url, **kwargs)
        if resp.status_code != 200:
            raise AcExploded(f"App API HTTP {resp.status_code}: {path}", url=url,
                             status_code=resp.status_code)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise WabbyWabbo(f"App API 响应不是 JSON: {path}") from exc
        if check and isinstance(payload, dict):
            result = payload.get('result')
            if result not in (0, None):
                detail = payload.get('error_msg') or payload.get('msg') or payload.get('message') or ''
                raise WabbyWabbo(f"App API {path} result={result!r} {detail}".strip())
        return payload

    @staticmethod
    def _request_id(request_id: str | None) -> str:
        return request_id or uuid.uuid4().hex

    # ---- P0：已验证匿名只读 ----
    def nav_bar(self) -> dict:
        """导航栏配置：GET /rest/app/configuration/navigationBar。"""
        return self._request('GET', '/rest/app/configuration/navigationBar')

    def search_recommend(self) -> dict:
        """搜索推荐/发现词：GET /rest/app/search/recommend。"""
        return self._request('GET', '/rest/app/search/recommend')

    def selection(self, mkey: str | None = None) -> dict:
        """精选页聚合数据：GET /rest/app/selection。"""
        return self._request('GET', '/rest/app/selection', params={'mkey': mkey})

    def selection_feed(self, pcursor: str = '', count: int = 10,
                       ext_params: str | None = None, mkey: str | None = None) -> dict:
        """精选 feed：POST /rest/app/selection/feed（表单）。"""
        return self._request('POST', '/rest/app/selection/feed', data={
            'mkey': mkey, 'pcursor': pcursor, 'count': count, 'extParams': ext_params,
        })

    def discovery_tags(self, pcursor: str = '', resource_count_per_tag: int = 3) -> dict:
        """发现页标签 feed：POST /rest/app/discovery/feed/tags（表单）。"""
        return self._request('POST', '/rest/app/discovery/feed/tags', data={
            'pcursor': pcursor, 'resourceCountPerTag': resource_count_per_tag,
        })

    def discovery_resources(self, pcursor: str = '') -> dict:
        """发现页资源 feed：POST /rest/app/discovery/feed/resources（表单）。"""
        return self._request('POST', '/rest/app/discovery/feed/resources', data={'pcursor': pcursor})

    def tag_feed(self, category_id: int = 0, pcursor: str = '', count: int = 10,
                 mkey: str | None = None) -> dict:
        """标签 feed：GET /rest/app/tag/feed。"""
        return self._request('GET', '/rest/app/tag/feed', params={
            'categoryId': category_id, 'count': count, 'pcursor': pcursor, 'mkey': mkey,
        })

    def feed_profile(self, user_id: int, pcursor: str = '', count: int = 10,
                     type: int | None = None, mkey: str | None = None) -> dict:
        """用户主页 feed：GET /rest/app/feed/profile。"""
        return self._request('GET', '/rest/app/feed/profile', params={
            'pcursor': pcursor, 'userId': user_id, 'count': count, 'mkey': mkey, 'type': type,
        })

    def feed_hot_bangumi(self, count: int = 10, pcursor: str = '',
                         access_token: str | None = None) -> dict:
        """热门番剧 feed：GET /rest/app/feed/hot/bangumi。"""
        return self._request('GET', '/rest/app/feed/hot/bangumi', params={
            'count': count, 'pcursor': pcursor, 'access_token': access_token,
        })

    def feed_related_general(self, resource_id: str | int, resource_type: int = 2,
                             count: int = 10, mkey: str | None = None) -> dict:
        """相关内容推荐：GET /rest/app/feed/related/general。"""
        return self._request('GET', '/rest/app/feed/related/general', params={
            'resourceId': str(resource_id), 'resourceType': resource_type,
            'count': count, 'mkey': mkey,
        })

    def feed_square(self, pcursor: str = '', count: int = 10,
                    mkey: str | None = None) -> dict:
        """广场动态 feed：GET /rest/app/feed/feedSquareV3。"""
        return self._request('GET', '/rest/app/feed/feedSquareV3', params={
            'pcursor': pcursor, 'count': count, 'mkey': mkey,
        })

    def tag_recommend(self, recommend_type: int = 0, count: int = 10) -> dict:
        """推荐话题/标签：GET /rest/app/tag/getRecommendList。"""
        return self._request('GET', '/rest/app/tag/getRecommendList', params={
            'recommendType': recommend_type, 'count': count,
        })

    def tag_categories(self) -> dict:
        """话题/标签分类：GET /rest/app/tag/getCategoryList。"""
        return self._request('GET', '/rest/app/tag/getCategoryList')

    def tag_resources(self, tag_id: int, pcursor: str = '', sort: str | None = None,
                      mkey: str | None = None) -> dict:
        """标签资源 feed：GET /rest/app/tag/getResourceFeed。"""
        return self._request('GET', '/rest/app/tag/getResourceFeed', params={
            'pcursor': pcursor, 'sort': sort, 'tagId': tag_id, 'mkey': mkey,
        })

    def channel_all(self) -> dict:
        """全部频道：POST /rest/app/channel/allChannels。"""
        return self._request('POST', '/rest/app/channel/allChannels')

    def channel_second_level(self, channel_id: int | str) -> dict:
        """二级频道模块：POST /rest/app/channel/secondLevel/pageModules（表单）。"""
        return self._request('POST', '/rest/app/channel/secondLevel/pageModules', data={
            'channelId': str(channel_id),
        })

    def channel_resources(self, channel_id: int | str, sort_field: str = '',
                          pcursor: str = '') -> dict:
        """二级频道资源列表：POST /rest/app/channel/secondLevel/resourceList（表单）。"""
        return self._request('POST', '/rest/app/channel/secondLevel/resourceList', data={
            'channelId': str(channel_id), 'sortField': sort_field, 'pcursor': pcursor,
        })

    def douga_info(self, douga_id: str | int, mkey: str | None = None,
                   video_id: str | int | None = None) -> dict:
        """视频详情：GET /rest/app/douga/info。"""
        return self._request('GET', '/rest/app/douga/info', params={
            'dougaId': str(douga_id), 'mkey': mkey,
            'videoId': None if video_id is None else str(video_id),
        })

    def video(self, douga_id: str | int, data: dict | None = None) -> AcVideo:
        """返回复用现有 ``AcVideo`` 的 App 视频对象（data 可传入已获取的 douga/info 响应）。"""
        payload = data if data is not None else self.douga_info(douga_id)
        video = AcVideo(self.acer, douga_id, payload)
        # 数据已由 App 接口提供：标记 page_text 非 None，避免 video() 的 _ensure_loaded 回源 Web 页覆盖数据或遇 403
        video.page_text = ''
        return video

    def play_m3u8_v2(self, video_id: int, resource_id: int, resource_type: int = 2,
                     mkey: str | None = None) -> dict:
        """App HLS 播放信息：GET /rest/app/play/playInfo/m3u8V2。"""
        return self._request('GET', '/rest/app/play/playInfo/m3u8V2', params={
            'videoId': video_id, 'resourceId': resource_id,
            'resourceType': resource_type, 'mkey': mkey,
        })

    def play_mp4(self, video_id: int, resource_id: str | int, resource_type: int = 2,
                 mkey: str | None = None) -> dict:
        """App MP4 播放信息：GET /rest/app/play/playInfo/mp4。"""
        return self._request('GET', '/rest/app/play/playInfo/mp4', params={
            'videoId': video_id, 'resourceId': str(resource_id),
            'resourceType': resource_type, 'mkey': mkey,
        })

    # ---- 弹幕只读 ----
    def new_danmaku_list(self, resource_id: int, resource_type: int = 9,
                         enable_advanced: bool = True, pcursor: str = '', count: int = 20,
                         sort_type: int = 1, asc: bool = False) -> dict:
        """App 弹幕列表：POST /rest/app/new-danmaku/list（表单）。

        resource_id 为视频 videoId（分 P id，不是 dougaId）；resource_type 默认 9。
        """
        return self._request('POST', '/rest/app/new-danmaku/list', data={
            'resourceId': resource_id, 'resourceType': resource_type,
            'enableAdvanced': enable_advanced, 'pcursor': pcursor, 'count': count,
            'sortType': sort_type, 'asc': asc,
        })

    def new_danmaku_poll(self, video_id: str | int, last_fetch_time: int = 0,
                         resource_type_id: int = 9) -> dict:
        """增量拉弹幕：POST /rest/app/new-danmaku/poll（表单）。"""
        return self._request('POST', '/rest/app/new-danmaku/poll', data={
            'videoId': str(video_id), 'lastFetchTime': last_fetch_time,
            'resourceTypeId': resource_type_id,
        })

    def new_danmaku_poll_by_position(self, resource_id: int, resource_type: int = 9,
                                     last_fetch_time: int = 0, position_from: int = 0,
                                     position_to: int = 0, enable_advanced: bool = True) -> dict:
        """按播放位置拉弹幕：POST /rest/app/new-danmaku/pollByPosition（表单）。"""
        return self._request('POST', '/rest/app/new-danmaku/pollByPosition', data={
            'resourceId': resource_id, 'resourceType': resource_type,
            'lastFetchTime': last_fetch_time, 'positionFromInclude': position_from,
            'positionToExclude': position_to, 'enableAdvanced': enable_advanced,
        })

    def new_danmaku_preload(self, video_id: str | int) -> dict:
        """弹幕预加载：POST /rest/app/new-danmaku/preload（表单）。"""
        return self._request('POST', '/rest/app/new-danmaku/preload', data={'videoId': str(video_id)})

    def danmaku(self, video_id: int, parent=None, count: int = 200,
                enable_advanced: bool = True, sort_type: int = 1, asc: bool = False,
                max_pages: int = 10) -> AcDanmaku:
        """返回复用现有 ``AcDanmaku`` 的 App 弹幕集合（自动分页，最多 max_pages 页）。"""
        all_data: list[dict] = []
        pcursor = ''
        seen_cursors: set[str] = set()
        page = 0
        while page < max(1, max_pages):
            payload = self.new_danmaku_list(
                video_id, resource_type=9, enable_advanced=enable_advanced,
                pcursor=pcursor, count=count, sort_type=sort_type, asc=asc,
            )
            page += 1
            items = payload.get('danmakus') or []
            all_data.extend(items)
            next_cursor = str(payload.get('pcursor') or '')
            total = int(payload.get('totalCount') or 0)
            if not items or not next_cursor or next_cursor in seen_cursors or (total and len(all_data) >= total):
                break
            seen_cursors.add(next_cursor)
            pcursor = next_cursor
        return AcDanmaku(self.acer, video_id, parent, data=all_data)

    # ---- 番剧 / 文章 / 用户 / 排行 ----
    def new_bangumi_detail(self, bangumi_id: int) -> dict:
        """番剧详情：POST /rest/app/new-bangumi/detail（表单）。"""
        return self._request('POST', '/rest/app/new-bangumi/detail', data={'bangumiId': bangumi_id})

    def new_bangumi_list(self, page_no: int = 1, page_size: int = 20, sort_type: int = 0,
                         asc: bool = False, is_new: bool = False, week_day: int = 0) -> dict:
        """番剧列表/时间表：POST /rest/app/new-bangumi/list（表单）。"""
        return self._request('POST', '/rest/app/new-bangumi/list', data={
            'pageNo': page_no, 'pageSize': page_size, 'sortType': sort_type,
            'asc': asc, 'isNew': is_new, 'weekDay': week_day,
        })

    def new_bangumi_index(self, entries: Iterable[int] | None = None, page_size: int = 20,
                          page_no: int = 1) -> dict:
        """番剧首页：GET /rest/app/new-bangumi/index。"""
        return self._request('GET', '/rest/app/new-bangumi/index', params={
            'entries': list(entries) if entries is not None else None,
            'pageSize': page_size, 'pageNo': page_no,
        })

    def new_bangumi_item_list(self, bangumi_id: int, page_size: int = 20, page_no: int = 1,
                              mkey: str | None = None) -> dict:
        """番剧分集列表：POST /rest/app/new-bangumi/itemList（表单）。"""
        return self._request('POST', '/rest/app/new-bangumi/itemList', data={
            'bangumiId': bangumi_id, 'pageSize': page_size, 'pageNo': page_no, 'mkey': mkey,
        })

    def new_bangumi_schedule(self) -> dict:
        """番剧时间表：POST /rest/app/new-bangumi/schedule。"""
        return self._request('POST', '/rest/app/new-bangumi/schedule')

    def article_info(self, article_id: str | int) -> dict:
        """文章信息：GET /rest/app/article/info；article_id 支持纯数字或 ac 前缀。"""
        if isinstance(article_id, str) and article_id.startswith('ac'):
            article_id = article_id[2:]
        return self._request('GET', '/rest/app/article/info', params={'articleId': str(article_id)})

    def article_channel_home(self) -> dict:
        """文章频道首页：GET /rest/app/articleChannel/home。"""
        return self._request('GET', '/rest/app/articleChannel/home')

    def article_channel_search(self, channel_id: int, day: int = 0, sort: int = 0,
                               realm: str = '', page: int = 1, page_size: int = 20) -> dict:
        """文章频道搜索：GET /rest/app/articleChannel/search。"""
        return self._request('GET', '/rest/app/articleChannel/search', params={
            'channelId': channel_id, 'day': day, 'sort': sort, 'realm': realm,
            'page': page, 'pageSize': page_size,
        })

    def article_channel_reco(self, page: int = 1, page_size: int = 20) -> dict:
        """文章频道推荐：GET /rest/app/articleChannel/recoNew。"""
        return self._request('GET', '/rest/app/articleChannel/recoNew', params={
            'page': page, 'pageSize': page_size,
        })

    def user_info(self, user_id: int) -> dict:
        """用户公开信息：GET /rest/app/user/userInfo。"""
        return self._request('GET', '/rest/app/user/userInfo', params={'userId': user_id})

    def rank_condition(self) -> dict:
        """榜单条件：GET /rest/app/rank/condition。"""
        return self._request('GET', '/rest/app/rank/condition')

    def rank_channel(self, rank_period: str = 'DAY', channel_id: int = 0,
                     mkey: str | None = None) -> dict:
        """频道榜单：GET /rest/app/rank/channel。"""
        return self._request('GET', '/rest/app/rank/channel', params={
            'rankPeriod': rank_period, 'channelId': channel_id, 'mkey': mkey,
        })

    def rank_hot(self, count: int = 20, pcursor: str = '', mkey: str | None = None) -> dict:
        """热门榜：GET /rest/app/rank/hot。"""
        return self._request('GET', '/rest/app/rank/hot', params={
            'count': count, 'pcursor': pcursor, 'mkey': mkey,
        })

    def rank_banana(self, rank_period: str = 'DAY') -> dict:
        """香蕉榜：GET /rest/app/rank/banana。"""
        return self._request('GET', '/rest/app/rank/banana', params={'rankPeriod': rank_period})

    def rank_young_star(self, rank_period: str = 'DAY') -> dict:
        """新星榜：POST /rest/app/rank/youngStar（表单）。"""
        return self._request('POST', '/rest/app/rank/youngStar', data={'rankPeriod': rank_period})

    # ---- 搜索 ----
    def search_video(self, keyword: str, request_id: str | None = None, sort_type: int = 1,
                     channel_id: int | None = None, pcursor: str = '',
                     mkey: str | None = None, arubamu_id: str | None = None) -> dict:
        """视频搜索：GET /rest/app/search/video。"""
        return self._request('GET', '/rest/app/search/video', params={
            'keyword': keyword, 'requestId': self._request_id(request_id),
            'sortType': sort_type, 'channelId': channel_id, 'pCursor': pcursor,
            'mkey': mkey, 'arubamuId': arubamu_id,
        })

    def search_complex(self, keyword: str, request_id: str | None = None, pcursor: str = '',
                       mkey: str | None = None, sort_type: int = 1) -> dict:
        """综合搜索：GET /rest/app/search/complex。"""
        return self._request('GET', '/rest/app/search/complex', params={
            'keyword': keyword, 'requestId': self._request_id(request_id),
            'pCursor': pcursor, 'mkey': mkey, 'sortType': sort_type,
        })

    def search_user(self, keyword: str, request_id: str | None = None, sort_type: int = 1,
                    pcursor: str = '', mkey: str | None = None) -> dict:
        """用户搜索：GET /rest/app/search/user。"""
        return self._request('GET', '/rest/app/search/user', params={
            'keyword': keyword, 'requestId': self._request_id(request_id),
            'sortType': sort_type, 'pCursor': pcursor, 'mkey': mkey,
        })

    def search_article(self, keyword: str, request_id: str | None = None, sort_type: int = 1,
                       pcursor: str = '') -> dict:
        """文章搜索：GET /rest/app/search/article。"""
        return self._request('GET', '/rest/app/search/article', params={
            'keyword': keyword, 'requestId': self._request_id(request_id),
            'sortType': sort_type, 'pCursor': pcursor,
        })

    def search_bgm(self, keyword: str, request_id: str | None = None, sort_type: int = 1,
                   pcursor: str = '') -> dict:
        """番剧搜索：GET /rest/app/search/bgm。"""
        return self._request('GET', '/rest/app/search/bgm', params={
            'keyword': keyword, 'requestId': self._request_id(request_id),
            'sortType': sort_type, 'pCursor': pcursor,
        })

    def search_album(self, keyword: str, request_id: str | None = None, sort_type: int = 1,
                     pcursor: str = '') -> dict:
        """合辑搜索：GET /rest/app/search/album。"""
        return self._request('GET', '/rest/app/search/album', params={
            'keyword': keyword, 'requestId': self._request_id(request_id),
            'sortType': sort_type, 'pCursor': pcursor,
        })

    def search_tag(self, keyword: str, request_id: str | None = None,
                   pcursor: str = '') -> dict:
        """标签搜索：GET /rest/app/search/tag。"""
        return self._request('GET', '/rest/app/search/tag', params={
            'keyword': keyword, 'requestId': self._request_id(request_id), 'pCursor': pcursor,
        })

    def search_suggest(self, keyword: str) -> dict:
        """搜索建议：GET /rest/app/search/suggest。"""
        return self._request('GET', '/rest/app/search/suggest', params={'keyword': keyword})

    def search_recommend_resource(self, tag_count: int = 3, count: int = 10) -> dict:
        """推荐搜索资源：GET /rest/app/search/recommend/resource。"""
        return self._request('GET', '/rest/app/search/recommend/resource', params={
            'tagCount': tag_count, 'count': count,
        })

    # ---- 直播观看（只读） ----
    def live_info(self, author_id: int) -> dict:
        """直播间基础信息：POST /rest/app/live/info?authorId=...。"""
        return self._request('POST', '/rest/app/live/info', params={'authorId': author_id})

    def live_tab_list(self, count: int = 10, pcursor: str = '', filters: str = '') -> dict:
        """直播 Tab 列表：POST /rest/app/live/liveTabList（表单）。"""
        return self._request('POST', '/rest/app/live/liveTabList', data={
            'count': count, 'pcursor': pcursor, 'filters': filters,
        })

    def live_channel(self, count: int = 10, pcursor: str = '', filters: str = '') -> dict:
        """直播频道：POST /rest/app/live/channel?count=...&pcursor=...&filters=...。"""
        return self._request('POST', '/rest/app/live/channel', params={
            'count': count, 'pcursor': pcursor, 'filters': filters,
        })

    def live_schedule_list(self, time_value: int = 0) -> dict:
        """直播日程：POST /rest/app/live/schedule/list（表单，字段 time）。"""
        return self._request('POST', '/rest/app/live/schedule/list', data={'time': time_value})

    def operations(self, pcursor: str = '', limit: int = 10) -> dict:
        """运营位/活动：POST /rest/app/operation/getOperations（表单）。"""
        return self._request('POST', '/rest/app/operation/getOperations', data={
            'pcursor': pcursor, 'limit': limit,
        })

    # ---- 登录态查询（P2）----
    @need_login
    def personal_info(self) -> dict:
        """当前登录用户信息：GET /rest/app/user/personalInfo（需登录）。"""
        return self._request('GET', '/rest/app/user/personalInfo')

    @need_login
    def message_load(self, type: int = 1, pcursor: str = '') -> dict:
        """App 消息中心列表：GET /rest/app/notify/load（需登录）。"""
        return self._request('GET', '/rest/app/notify/load', params={'type': type, 'pCursor': pcursor})

    @need_login
    def message_clear(self) -> dict:
        """清空 App 消息中心：GET /rest/app/notify/clear（需登录）。"""
        return self._request('GET', '/rest/app/notify/clear')

    @need_login
    def message_config(self, mkey: str | None = None) -> dict:
        """消息配置：GET /rest/app/notify/getMessageConfig（需登录）。"""
        return self._request('GET', '/rest/app/notify/getMessageConfig', params={'mkey': mkey})

    @need_login
    def clock(self, access_token: str | None = None) -> dict:
        """未读/消息时钟：GET /rest/app/clock/r（需登录）。"""
        return self._request('GET', '/rest/app/clock/r', params={'access_token': access_token})

    @need_login
    def history_list(self, pcursor: str = '', resource_types: Iterable[int] | None = None) -> dict:
        """App 浏览历史：POST /rest/app/browse/history/list（需登录）。"""
        return self._request('POST', '/rest/app/browse/history/list', data={
            'pcursor': pcursor,
            'resourceTypes': list(resource_types) if resource_types is not None else None,
        })

    @need_login
    def later_list(self, pcursor: str = '', count: int = 20) -> dict:
        """稍后再看列表：POST /rest/app/waitingList?pcursor=...&count=...（需登录）。"""
        return self._request('POST', '/rest/app/waitingList', params={'pcursor': pcursor, 'count': count})

    @need_login
    def task_panel(self) -> dict:
        """任务面板：GET /rest/app/task/taskPanel（需登录）。"""
        return self._request('GET', '/rest/app/task/taskPanel')

    @need_login
    def task_completion(self) -> dict:
        """任务完成状态：GET /rest/app/task/taskCompletionStatus（需登录）。"""
        return self._request('GET', '/rest/app/task/taskCompletionStatus')

    @need_login
    def tag_stow_list(self, pcursor: str = '', count: int = 20) -> dict:
        """我关注的话题/标签：GET /rest/app/user/getStowTagList（需登录）。"""
        return self._request('GET', '/rest/app/user/getStowTagList', params={'pcursor': pcursor, 'count': count})

    @need_login
    def wallet_balance(self) -> dict:
        """钱包余额：POST /rest/app/pay/wallet/balance（需登录）。"""
        return self._request('POST', '/rest/app/pay/wallet/balance')

    @need_login
    def wallet_coupons(self) -> dict:
        """我的优惠券：GET /rest/app/pay/coupon/userCoupons（需登录）。"""
        return self._request('GET', '/rest/app/pay/coupon/userCoupons')

    @need_login
    def wallet_coupon_records(self, status: int = 0, pcursor: str = '') -> dict:
        """优惠券记录：GET /rest/app/pay/coupon/userCouponRecords（需登录）。"""
        return self._request('GET', '/rest/app/pay/coupon/userCouponRecords', params={
            'status': status, 'pcursor': pcursor,
        })

    @need_login
    def wallet_pay_records(self, type: int = 0, pcursor: str = '') -> dict:
        """支付记录：GET /rest/app/pay/coupon/payRecords（需登录）。"""
        return self._request('GET', '/rest/app/pay/coupon/payRecords', params={'type': type, 'pcursor': pcursor})

    @need_login
    def wallet_deposit_products(self) -> dict:
        """押金商品：GET /rest/app/pay/deposit/products（需登录）。"""
        return self._request('GET', '/rest/app/pay/deposit/products')

    @need_login
    def wallet_deposit_gifts(self) -> dict:
        """押金礼包：GET /rest/app/pay/deposit/giftsShow（需登录）。"""
        return self._request('GET', '/rest/app/pay/deposit/giftsShow')

    @need_login
    def wallet_reward_card_info(self, resource_id: str | int, resource_type: int = 2,
                                position: str = '') -> dict:
        """打赏卡片信息：POST /rest/app/pay/reward/resource/cardInfo（需登录）。"""
        return self._request('POST', '/rest/app/pay/reward/resource/cardInfo', data={
            'resourceId': str(resource_id), 'resourceType': resource_type, 'position': position,
        })

    @need_login
    def favorite_bangumi_feed(self, pcursor: str = '', count: int = 10,
                              access_token: str | None = None) -> dict:
        """收藏/追番 feed：GET /rest/app/feed/favorite/bangumi（需登录）。"""
        return self._request('GET', '/rest/app/feed/favorite/bangumi', params={
            'pcursor': pcursor, 'count': count, 'access_token': access_token,
        })

    @need_login
    def follow_feed(self, pcursor: str = '', count: int = 10,
                    resource_types: Iterable[int] | None = None,
                    follow_types: Iterable[int] | None = None,
                    repost_types: Iterable[int] | None = None,
                    mkey: str | None = None) -> dict:
        """关注动态 feed：GET /rest/app/feed/followFeedV2（需登录）。"""
        return self._request('GET', '/rest/app/feed/followFeedV2', params={
            'pcursor': pcursor, 'count': count, 'mkey': mkey,
            'resourceTypes': list(resource_types) if resource_types is not None else None,
            'followTypes': list(follow_types) if follow_types is not None else None,
            'repostTypes': list(repost_types) if repost_types is not None else None,
        })

    @need_login
    def follow_douga_feed(self, pcursor: str = '', count: int = 10,
                          mkey: str | None = None) -> dict:
        """关注视频 feed：GET /rest/app/feed/followDougaFeed（需登录）。"""
        return self._request('GET', '/rest/app/feed/followDougaFeed', params={
            'pcursor': pcursor, 'count': count, 'mkey': mkey,
        })

    @need_login
    def relation_groups(self) -> dict:
        """关注分组：GET /rest/app/relation/getGroups（需登录）。"""
        return self._request('GET', '/rest/app/relation/getGroups')

    @need_login
    def relation_follows(self, to_user_id: str | int = '', pcursor: str = '', count: int = 20,
                         action: int = 0, page: int | None = None,
                         group_id: str | None = None) -> dict:
        """关注/粉丝列表：GET /rest/app/relation/getFollows（需登录）。"""
        return self._request('GET', '/rest/app/relation/getFollows', params={
            'toUserId': str(to_user_id), 'pcursor': pcursor, 'count': count,
            'action': action, 'page': page, 'groupId': group_id,
        })

    @need_login
    def relation_is_following(self, to_user_ids: str | Iterable[int | str]) -> dict:
        """是否已关注：GET /rest/app/relation/isFollowing（需登录）。"""
        ids = ','.join(str(x) for x in to_user_ids) if isinstance(to_user_ids, (list, tuple, set)) else str(to_user_ids)
        return self._request('GET', '/rest/app/relation/isFollowing', params={'toUserIds': ids})

    @need_login
    def relation_followings_with_groups(self) -> dict:
        """全部关注及分组信息：GET /rest/app/relation/getAllFollowingsWithGroupsInfo（需登录）。"""
        return self._request('GET', '/rest/app/relation/getAllFollowingsWithGroupsInfo')

    @need_login
    def relation_specify_group(self, to_user_id: str | int) -> dict:
        """指定用户的分组：GET /rest/app/relation/getSpecifyUserGroupId（需登录）。"""
        return self._request('GET', '/rest/app/relation/getSpecifyUserGroupId', params={'toUserId': str(to_user_id)})

    @need_login
    def fansclub_medal_list(self, uper_id: str | int) -> dict:
        """守护团勋章列表：POST /rest/app/fansClub/fans/medal/list（需登录）。"""
        return self._request('POST', '/rest/app/fansClub/fans/medal/list', data={'uperId': str(uper_id)})

    @need_login
    def fansclub_medal_detail(self, uper_id: str | int) -> dict:
        """守护团勋章详情：POST /rest/app/fansClub/fans/medal/detail（需登录）。"""
        return self._request('POST', '/rest/app/fansClub/fans/medal/detail', data={'uperId': str(uper_id)})

    @need_login
    def fansclub_medal_extra_info(self, uper_id: str | int) -> dict:
        """守护团勋章附加信息：POST /rest/app/fansClub/fans/medal/extraInfo（需登录）。"""
        return self._request('POST', '/rest/app/fansClub/fans/medal/extraInfo', data={'uperId': str(uper_id)})

    @need_login
    def fansclub_user_info(self, user_id: str | int) -> dict:
        """守护团用户信息：POST /rest/app/fansClub/user/info（需登录）。"""
        return self._request('POST', '/rest/app/fansClub/user/info', data={'userId': str(user_id)})

    @need_login
    def fansclub_live_medal_info(self, uper_id: str | int) -> dict:
        """直播间勋章信息：POST /rest/app/fansClub/live/medalInfo（需登录）。"""
        return self._request('POST', '/rest/app/fansClub/live/medalInfo', data={'uperId': str(uper_id)})

    @need_login
    def favorite_folders(self, resource_id: str | int | None = None) -> dict:
        """收藏夹列表：POST /rest/app/favorite/folder/list（需登录）。"""
        return self._request('POST', '/rest/app/favorite/folder/list', data={
            'resourceId': None if resource_id is None else str(resource_id),
        })

    @need_login
    def favorite_folder_info(self, folder_id: str | int) -> dict:
        """收藏夹信息：POST /rest/app/favorite/folder/info（需登录）。"""
        return self._request('POST', '/rest/app/favorite/folder/info', data={'folderId': str(folder_id)})

    @need_login
    def favorite_douga_list(self, cursor: str = '', count: int = 20) -> dict:
        """收藏的视频：POST /rest/app/favorite/dougaList（需登录）。"""
        return self._request('POST', '/rest/app/favorite/dougaList', data={'cursor': cursor, 'count': count})

    @need_login
    def favorite_article_list(self, cursor: str = '', count: int = 20) -> dict:
        """收藏的文章：POST /rest/app/favorite/articleList（需登录）。"""
        return self._request('POST', '/rest/app/favorite/articleList', data={'cursor': cursor, 'count': count})

    @need_login
    def favorite_album_list(self, cursor: str = '', count: int = 20) -> dict:
        """收藏的合辑：POST /rest/app/favorite/albumList（需登录）。"""
        return self._request('POST', '/rest/app/favorite/albumList', data={'cursor': cursor, 'count': count})

    @need_login
    def favorite_bangumi_list(self, cursor: str = '', count: int = 20) -> dict:
        """收藏/追番的番剧：POST /rest/app/favorite/bangumiList（需登录）。"""
        return self._request('POST', '/rest/app/favorite/bangumiList', data={'cursor': cursor, 'count': count})

    @need_login
    def favorite_is_favorite(self, resource_ids: str | Iterable[str | int],
                             resource_type: int = 2) -> dict:
        """是否已收藏：POST /rest/app/favorite/isFavorite（需登录）。"""
        ids = ','.join(str(x) for x in resource_ids) if isinstance(resource_ids, (list, tuple, set)) else str(resource_ids)
        return self._request('POST', '/rest/app/favorite/isFavorite', data={
            'resourceIds': ids, 'resourceType': resource_type,
        })

    @need_login
    def arubamu_get_by_id(self, arubamu_id: int) -> dict:
        """合辑详情：GET /rest/app/arubamu/getById（需登录）。"""
        return self._request('GET', '/rest/app/arubamu/getById', params={'arubamuId': arubamu_id})

    @need_login
    def arubamu_content_list(self, arubamu_id: int, page: int = 1, size: int = 20) -> dict:
        """合辑内容列表：GET /rest/app/arubamu/content/list（需登录）。"""
        return self._request('GET', '/rest/app/arubamu/content/list', params={
            'page': page, 'size': size, 'arubamuId': arubamu_id,
        })

    @need_login
    def arubamu_my_list(self, page: int = 1, size: int = 20) -> dict:
        """我的合辑：GET /rest/app/arubamu/my/list（需登录）。"""
        return self._request('GET', '/rest/app/arubamu/my/list', params={'page': page, 'size': size})

    @need_login
    def manage_video_list(self, douga_id: str | int = '') -> dict:
        """稿件管理视频列表：POST /rest/app/manage/getVideoList（需登录）。"""
        return self._request('POST', '/rest/app/manage/getVideoList', data={'dougaId': str(douga_id)})

    @need_login
    def manage_douga_list(self) -> dict:
        """稿件管理稿件列表：POST /rest/app/manage/getDougaList（需登录）。"""
        return self._request('POST', '/rest/app/manage/getDougaList')

    def raw(self, method: str, path: str, *, params: dict[str, Any] | None = None,
            data: dict[str, Any] | None = None, check: bool = True) -> Any:
        """直接调用尚未封装的 App 接口（path 以 / 开头）。"""
        if not path.startswith('/'):
            raise ValueError('path 必须以 / 开头')
        return self._request(method, path, params=params, data=data, check=check)

    def __repr__(self) -> str:
        return f"AcApp(base_url={self.base_url!r})"
