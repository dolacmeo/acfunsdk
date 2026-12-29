# coding=utf-8
"""栏目（AcChannel）、栏目区块（ChannelBlock）与区块内容（BlockContent）页面对象。"""
from .utils import json, time, Bs
from .utils import AcSource, match1
from ..exceptions import TingBuDong
from .video import AcVideo

__author__ = 'dolacmeo'


class BlockContent:
    """栏目区块中的内容条目，可按类型展开为视频/文章/番剧/用户/图片对象。"""
    raw_data = None

    def __init__(self, acer, raw_data: dict):
        self.acer = acer
        self.raw_data = raw_data

    def __repr__(self):
        if self.name:
            key = f"[{self.keyname}]" if self.keyname else ""
            return f"AcContent({self.name}{key})"
        return f"AcContent(#{self.blockId} Σ{self.contentCount})"

    @property
    def blockId(self):
        """区块 ID。"""
        return self.raw_data.get('blockId')

    @property
    def name(self):
        """区块名称。"""
        return self.raw_data.get('name')

    @property
    def keyname(self):
        """区块接口参数（interfaceParameter）。"""
        return self.raw_data.get('interfaceParameter', '').strip()

    @property
    def contentCount(self):
        """区块内容数量。"""
        return self.raw_data.get('contentCount')

    def list(self, obj: bool = True) -> dict | None:
        """返回区块内容；obj=False 返回原始数据，否则转换为资源对象列表。"""
        if obj is False:
            return self.raw_data.get('webContents')
        data_list = list()
        for v in self.raw_data.get('webContents') or []:
            media_type = v.get('mediaType')
            media_id = v.get('mediaId')
            if media_type == 0 and media_id is not None:
                data_list.append(self.acer.acfun.AcVideo(media_id))
            elif media_type == 1 and media_id is not None:
                data_list.append(self.acer.acfun.AcArticle(media_id))
            elif media_type == 2 and media_id is not None:
                data_list.append(self.acer.acfun.AcBangumi(media_id))
            elif media_type == 4:
                uid = v.get('userId') or media_id
                if uid:
                    data_list.append(self.acer.acfun.AcUp(uid))
            elif media_type == 8:
                data_list.append(self.acer.acfun.AcImage(v.get('image'), v.get('link'), v.get('title')))
        return data_list


class ChannelBlock:
    """栏目区块：包含区块名称、类型与内容列表。"""
    raw_data = None

    def __init__(self, acer, raw_data: dict):
        self.acer = acer
        self.raw_data = raw_data

    @property
    def name(self):
        """区块名称。"""
        return self.raw_data.get('name', '').strip()

    @property
    def blockType(self):
        """区块类型。"""
        return self.raw_data.get('blockType')

    def __repr__(self):
        return f"AcBlock(#{self.blockType} {self.name})"

    def list(self, obj: bool = True) -> dict | None:
        """返回区块内的 BlockContent 列表；obj=False 返回原始数据。"""
        if obj is False:
            return self.raw_data.get('content', [])
        return [BlockContent(self.acer, content) for content in self.raw_data.get('content', [])]


class AcChannel:
    """栏目页：分区信息、热门词、区块列表、排行榜与文章/视频列表。"""
    page_obj = None
    raw_data = None
    parent_data = None
    sub_data = None
    is_main = False
    is_404 = False

    def __init__(self, acer, cid):
        self.acer = acer
        self.cid = str(cid)
        self.page_obj = None
        self.raw_data = None
        self.nav_data = None
        self.parent_data = None
        self.sub_data = None
        self.is_main = False
        self.is_404 = False
        self.loading()

    @property
    def ctype(self):
        """栏目类型：main、wen 或 videos。"""
        if self.is_404:
            return None
        if self.is_main:
            if self.cid != '63':
                return 'main'
            return 'wen'
        if self.parent_data['channelId'] == '63':
            return 'wen'
        return 'videos'

    @property
    def referer(self):
        """栏目页地址。"""
        return f"{AcSource.routes['index']}/v/list{self.cid}/index.htm"

    @property
    def _main_channels(self):
        return {x["channelId"]: x for x in AcSource.channel_data}

    @property
    def name(self):
        """栏目名称。"""
        if self.nav_data is None:
            return None
        return self.nav_data.get('name')

    def __repr__(self):
        if self.is_404 is True:
            return f"AcChannel(#{self.cid} 404)"
        return f"AcChannel(#{self.cid} {self.name})"

    def _get_channel_info(self):
        for channel in AcSource.channel_data:
            if self.cid == channel['channelId']:
                self.nav_data = channel
                self.sub_data = channel["children"]
                break
            for sub in channel['children']:
                if self.cid == sub['channelId']:
                    self.parent_data = channel
                    self.nav_data = sub
                    break
        self.is_main = self.parent_data is None
        if self.nav_data is None:
            self.is_404 = True

    def loading(self):
        """从静态分区表匹配栏目信息，主栏目时抓取页面并解析初始状态数据。"""
        self._get_channel_info()
        if self.is_404:
            return False
        if not self.is_main:
            return False
        page_req = self.acer._request("GET", self.referer)
        self.page_obj = Bs(page_req.text, 'lxml')
        json_text = match1(page_req.text, r"(?s)__INITIAL_STATE__\s*=\s*(\{.*?\});")
        if json_text is None:
            self.is_404 = True
            return False
        self.raw_data = json.loads(json_text)

    def hot_words(self) -> dict | None:
        """获取主栏目的热门搜索词列表。"""
        if not self.is_main or not isinstance(self.raw_data, dict):
            return None
        return (self.raw_data.get('channel') or {}).get('hotWordList')

    def blocks(self):
        """获取主栏目的区块（ChannelBlock）列表。"""
        if not self.is_main or not isinstance(self.raw_data, dict):
            return None
        if self.cid == '63':
            block_list = (self.raw_data.get('article') or {}).get('blockList') or []
        else:
            block_list = (self.raw_data.get('channel') or {}).get('blockList') or []
        return [ChannelBlock(self.acer, data) for data in block_list]

    def ranks(self, limit: int = 50, date_range: str | None = None):
        """返回当前栏目对应的 AcRank 排行榜对象。"""
        if self.is_main:
            cid = int(self.cid)
            sub_cid = None
        else:
            cid = int(self.parent_data['channelId'])
            sub_cid = int(self.cid)
        return self.acer.acfun.AcRank(cid, sub_cid, limit, date_range=date_range)

    def articles(self) -> dict | None:
        """返回当前栏目对应的 AcWen 文章流对象。"""
        if self.ctype != 'wen':
            return None
        if self.cid == '63':
            return self.acer.acfun.AcWen()
        rids = list()
        for item in self.nav_data.get("realms", []):
            rids.append(item['realmId'])
        return self.acer.acfun.AcWen(rids)

    def videos(self,
               page: int = 1,
               sortby: str | None = None,
               duration: str | None = None,
               datein: str | None = None,
               obj: bool = True) -> dict | None:
        """分页获取栏目视频列表；obj=False 返回原始字典列表。"""
        if self.ctype != 'videos':
            return None
        sortby_list = {
            "rankScore": "综合",
            "createTime": "最新投稿",
            "viewCount": "播放最多",
            "commentCount": "评论最多",
            "bananaCount": "投蕉最多",
            "danmakuCount": "弹幕最多"
        }
        if sortby is not None and sortby not in sortby_list:
            raise ValueError(f"sortby 无效: {sortby!r}")
        duration_list = {
            "all": "全部",
            "0,5": "5分钟以下",
            "5,30": "5-30分钟",
            "30,60": "30-60分钟",
            "60,": "60分钟以上"
        }
        if duration is not None and duration not in duration_list:
            raise ValueError(f"duration 无效: {duration!r}")
        datein_list = {
            "default": "近三个月",
            "20200101,20210101": "2020",
            "20190101,20200101": "2019",
            "20180101,20190101": "2018",
            "20170101,20180101": "2017",
            "20160101,20170101": "2016",
            "20150101,20160101": "2015",
            "20100101,20150101": "2014-2010",
            ",20100101": "更早",
        }
        if datein is not None and datein not in datein_list:
            raise ValueError(f"datein 无效: {datein!r}")
        api_req = self.acer._request("GET", self.referer, params={
            "sortField": "rankScore" if sortby is None else sortby,
            "duration": "all" if duration is None else duration,
            "date": "default" if datein is None else datein,
            "page": page,
            "quickViewId": "listwrapper",
            "reqID": 0,
            "ajaxpipe": 1,
            "t": str(time.time_ns())[:13]
        })
        if not api_req.text.endswith("/*<!-- fetch-stream -->*/"):
            raise TingBuDong("栏目视频列表响应缺少 fetch-stream 尾标")
        api_data = json.loads(api_req.text[:-25])
        api_obj = Bs(api_data.get('html', ''), 'lxml')
        v_datas = list()
        for item in api_obj.select('.list-content-item'):
            item_data = {
                'ac_num': item.select_one('.list-content-top').attrs['href'][5:],
                'title': item.select_one('.list-content-title').a.attrs['title'],
                'duration': item.select_one('.danmaku-mask .video-time').text,
                'commentCountShow': item.select_one('.list-content-data .commentCount').text,
                'viewCountShow': item.select_one('.list-content-data .viewCount').text,
                'coverUrl': item.select_one('.list-content-cover').attrs['src'],
                'user': {
                    'id': item.select_one('.list-content-uplink').attrs['data-uid'],
                    'name': item.select_one('.list-content-uplink').attrs['title'],
                }
            }
            if obj is True:
                v_datas.append(AcVideo(self.acer, item_data['ac_num'], item_data))
            else:
                v_datas.append(item_data)
        return v_datas
