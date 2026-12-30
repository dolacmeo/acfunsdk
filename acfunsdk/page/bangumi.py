# coding=utf-8
"""番剧（AcBangumi）与番剧列表（AcBangumiList）页面对象。"""
import logging
from .utils import json, math, time, parse, Bs, Literal
from .utils import AcSource, AcDetail, not_404, match1
from ..exceptions import WabbyWabbo

__author__ = 'dolacmeo'


class AcBangumi(AcDetail):
    """番剧详情：分集列表、标题封面、相关季与分P列表。"""

    def __init__(self, acer, rid: str | int, data: dict | None = None):
        if isinstance(rid, str):
            if rid.startswith('aa'):
                rid = rid[2:]
            if "_36188_" in rid:
                rid = rid.split('_36188_')[0]
        super().__init__(acer, 1, rid, data)

    @not_404
    def video(self, index: int = 0):
        """按分集索引获取 VideoItem。"""
        self._ensure_loaded()
        if index not in range(len(self.episode_data)):
            raise IndexError(f"分集索引越界: {index!r}，共 {len(self.episode_data)} 集")
        vid = self.episode_data[index]
        ends = f"_36188_{vid['videoId']}" if index > 0 else ""
        title = "" if len(self.episode_data) == 1 else vid['episodeName']
        return self.get_video(vid['videoId'], title, f"{self.referer}{ends}")

    @property
    @not_404
    def bangumi_data(self):
        """番剧主数据字典。"""
        return self.raw_data.get("data")

    @property
    @not_404
    def bangumi_list(self):
        """番剧分集列表数据。"""
        return self.raw_data.get("list")

    @property
    @not_404
    def episode_data(self):
        """番剧分集条目列表。"""
        return self.bangumi_list.get('items', [])

    @property
    def title(self):
        """番剧标题。"""
        if self.is_404:
            return self._msg['404']
        return (self.bangumi_data or {}).get('bangumiTitle')

    @property
    def cover(self):
        """番剧封面（默认横版）。"""
        if self.is_404:
            return None
        return self.cover_image()

    def cover_image(self, v_or_h: Literal["v", "h", "V", "H"] = "h"):  # noqa: F821
        """返回指定方向（v/h）的番剧封面地址。"""
        return (self.bangumi_data or {}).get(f"bangumiCoverImage{v_or_h.upper()}")

    @property
    def view_count(self) -> int:
        """番剧播放量（playCount）。"""
        return (self.raw_data.get("data") or {}).get("playCount", 0)

    @property
    def like_count(self) -> int:
        """番剧点赞数（bangumiLikeCount）。"""
        return (self.raw_data.get("data") or {}).get("bangumiLikeCount", 0)

    @property
    def stow_count(self) -> int:
        """番剧收藏数（stowCount）。"""
        return (self.raw_data.get("data") or {}).get("stowCount", 0)

    @property
    def banana_count(self) -> int:
        """番剧投蕉数（bananaCount）。"""
        return (self.raw_data.get("data") or {}).get("bananaCount", 0)

    @property
    def comment_count(self) -> int:
        """番剧评论数（commentCount）。"""
        return (self.raw_data.get("data") or {}).get("commentCount", 0)

    def __repr__(self):
        return f"AcBangumi([aa{self.resource_id}]{self.title})".encode(errors='replace').decode()

    @not_404
    def season(self, obj: bool = False):
        """获取相关番剧（季）；obj=True 时返回 AcBangumi 列表。"""
        season_data = self.bangumi_data.get('relatedBangumis', [])
        if obj is False:
            return season_data
        seasons = list()
        for x in season_data:
            seasons.append(AcBangumi(self.acer, x['id']))
        return seasons

    def get_part_list(self, aa_num: str | None = None):
        """获取分P列表；aa_num 为空时返回当前番剧分集数据，否则抓取指定番剧的 partlist。"""
        if aa_num is None:
            return self.bangumi_list.get("items", [])
        param = {"quickViewId": "pagelet_partlist", "ajaxpipe": 1}
        api_req = self.acer._request("GET", f"{AcSource.routes['bangumi']}{aa_num}", params=param)
        if not api_req.text.endswith("/*<!-- fetch-stream -->*/"):
            raise WabbyWabbo("番剧 partlist 响应缺少 fetch-stream 尾标")
        api_data = json.loads(api_req.text[:-25])
        v_script = match1(api_data['html'].replace(" ", ""), r"partsData=((?=\{)[^\s]*(?<=\}))\<\/script\>")
        part_list = json.loads(v_script)
        return part_list.get("items", [])


class AcBangumiList:
    """番剧列表页：解析筛选菜单并分页获取番剧列表。"""
    page_obj = None
    default_filter = None

    def __init__(self, acer):
        self.acer = acer
        self.menu_filter = []
        self.loading()

    def __repr__(self):
        return "AcBangumiList(番剧列表 - AcFun弹幕视频网)"

    @property
    def referer(self):
        """番剧列表页地址。"""
        return f"{AcSource.routes['bangumi_list']}"

    def loading(self):
        """抓取番剧列表页并解析筛选菜单与默认筛选值。"""
        self.menu_filter = []
        index_req = self.acer._request("GET", AcSource.routes['bangumi_list'])
        self.page_obj = Bs(index_req.text, 'lxml')
        firsts = []
        for menu in self.page_obj.select(".ac-menu .ac-menu-filter"):
            menu_id = int(menu.attrs['data-id'])
            filter_title = menu.select_one('.ac-menu-filter-title').text.replace(":", "")
            filter_item = {item.attrs['data-id']: item.text for item in menu.select(".ac-menu-filter-item")}
            self.menu_filter.append({'title': filter_title, 'item': filter_item, 'menu_id': menu_id})
            default_id = menu.select_one(".ac-menu-filter-item").attrs['data-id']
            firsts.append([menu_id, default_id])
        self.menu_filter = sorted(self.menu_filter, key=lambda m: m['menu_id'])
        firsts = sorted(firsts, key=lambda i: i[0])
        self.default_filter = ",".join([n[1] for n in firsts])

    def _filter_check(self, filters: str | list):
        filters = filters.split(",") if isinstance(filters, str) else filters
        if not isinstance(filters, (list, tuple)):
            return False
        if len(filters) != len(self.menu_filter):
            return False
        for n in range(len(filters)):
            if filters[n] not in self.menu_filter[n]['item']:
                logging.warning("%s not in %s: %s", filters[n], self.menu_filter[n]['title'],
                                list(self.menu_filter[n]['item'].keys()))
                return False
        return True

    def tans_filters(self, words: str | list) -> str | bool:
        """把筛选项文本（逗号分隔或列表）转换为接口所需的筛选 ID 串。"""
        filters = words.split(",") if isinstance(words, str) else words
        if not isinstance(filters, (list, tuple)):
            return False
        if len(filters) != len(self.menu_filter):
            return False
        v = list()
        for n in range(len(filters)):
            if filters[n] not in self.menu_filter[n]['item'].values():
                return False
            _inverse = {v: k for k, v in self.menu_filter[n]['item'].items()}
            v.append(_inverse[filters[n]])
        return ",".join(v)

    def page_from_url(self, full_url: str, obj: bool = False):
        """从完整列表页 URL 解析 filters/pageNum 并获取对应页数据。"""
        filters = self.default_filter
        page = 1
        param = parse.urlsplit(full_url).query
        param = parse.parse_qs(param)
        if "filters" in param:
            filters = param['filters'][0]
        if "pageNum" in param:
            page = int(param['pageNum'][0])
        return self.page(filters, page, obj)

    def page(self, filters: str | list | None = None, page: int = 1, obj: bool = False) -> dict | None:
        """按筛选条件与页码获取番剧列表；obj=True 时返回 AcBangumi 列表。"""
        filters = self.default_filter if filters is None else filters
        if self._filter_check(filters) is False:
            return None
        filters = ",".join(filters) if isinstance(filters, list) else filters
        param = {
            "quickViewId": "bangumiList",
            "filters": filters,
            "reqID": 1, "ajaxpipe": 1,
            "pageNum": page,
            "t": str(time.time_ns())[:13]
        }
        page_req = self.acer._request("GET", AcSource.routes['bangumi_list'], params=param)
        if not page_req.text.endswith("/*<!-- fetch-stream -->*/"):
            return None
        api_data = json.loads(page_req.text[:-25])
        page_obj = Bs(api_data.get('html', ''), 'lxml')
        ac_list = page_obj.select_one(".ac-mod-list")
        if ac_list is None:
            return None
        item_total = int(ac_list.attrs['data-totalcount'])
        page_size = int(ac_list.attrs['data-pagesize'])
        if page_size <= 0:
            return None
        max_page = math.ceil(item_total / page_size)
        items = list()
        for item in ac_list.select("li.ac-mod-li"):
            latest_item = item.select_one('.ac-mod-title > em')
            item_data = {
                "aa_num": item.attrs['data-aid'],
                "link": item.select_one('.ac-mod-link').attrs['href'],
                "cover": item.select_one('img.ac-mod-cover').attrs['src'],
                "cover_stats": item.select_one('.ac-mod-cover-stats').text,
                "need_pay": item.select_one('.pay-toast') is not None,
                "title": item.select_one('.ac-mod-title').text,
                "latestItem": latest_item.text if latest_item is not None else "",
            }
            if obj is True:
                items.append(AcBangumi(self.acer, item_data['aa_num']))
            else:
                items.append(item_data)
        return {
            "items": items,
            "page_now": page,
            "page_total": max_page,
            "page_size": page_size,
            "total_count": item_total
        }

    pass
