# coding=utf-8
"""辅助页面对象：链接、图片、帮助、站点信息、举报、学院、下载、实验室与放映室。"""
from .utils import httpx, Bs, json
from .utils import AcSource, VideoItem, url_complete
from ..exceptions import TingBuDong

__author__ = 'dolacmeo'


class AcLink:
    """链接对象：保存标题与补全后的 URL，可解析为对应页面/资源对象。"""

    def __init__(self, acer, url, title=None):
        self.acer = acer
        self.title = title
        self.url = url_complete(url)

    def __repr__(self):
        show_link = f" >> {self.url}" if self.url else ""
        return f"AcLink({self.title or ''}{show_link})"

    def container(self) -> object | None:
        """解析链接指向的页面或资源对象。"""
        return self.acer.get(self.url)


class AcImage:
    """图片对象：保存图片地址、名称与跳转链接，可解析跳转目标。"""

    def __init__(self, acer, src, url=None, name=None):
        self.acer = acer
        self.src = url_complete(src)
        self.name = name
        self.url = url_complete(url)

    def __repr__(self):
        show_link = f" >> {self.url}" if self.url else ""
        return f"AcImg({self.name}[{self.src}]{show_link})"

    def container(self) -> object | None:
        """解析图片跳转链接指向的页面或资源对象。"""
        return self.acer.get(self.url)


class AcHelp:
    """帮助中心：加载分类与常见问题，查询分类子问题与问题详情。"""
    banner = "https://ali-imgs.acfun.cn/kos/nlav10360/static/img/help-banner.740f1669.png"
    category = None
    hots = None

    def __init__(self):
        self.loading()

    @property
    def referer(self):
        """帮助中心地址。"""
        return f"{AcSource.routes['help']}"

    def loading(self):
        """拉取帮助分类与热门问题数据。"""
        tab_req = httpx.post(AcSource.apis['feedback_tab'], json={"appType": "acfun_m"}, timeout=10)
        tab_data = tab_req.json()
        if tab_data.get("result") != 1:
            raise TingBuDong(f"feedback_tab result={tab_data.get('result')!r}")
        for x in tab_data.get("tabFaqs", []):
            if x['tab'] == 'all':
                self.category = {str(c['id']): c for c in x['faqs']}
            if x['tab'] == 'common':
                self.hots = x

    def tab(self, parent_id: str):
        """获取指定分类下的子问题列表。"""
        if not self.category or parent_id not in self.category:
            return None
        children_req = httpx.post(AcSource.apis['feedback_children'],
                                  json={"appType": "acfun_m", "parentId": parent_id}, timeout=10)
        children_data = children_req.json()
        if children_data.get("result") != 1:
            raise TingBuDong(f"feedback_children result={children_data.get('result')!r}")
        return children_data.get("children")

    def get(self, question_id: str):
        """获取指定问题的详情。"""
        question_req = httpx.post(AcSource.apis['feedback_question'],
                                  json={"appType": "acfun_m", "questionId": question_id}, timeout=10)
        question_data = question_req.json()
        if question_data.get("result") != 1:
            raise TingBuDong(f"feedback_question result={question_data.get('result')!r}")
        return question_data


class AcInfo:
    """AcFun 站点信息常量：关于、联系、协议、隐私、等级与会员特权。"""
    referer = f"{AcSource.routes['info']}"

    about = {
        "url": "https://www.acfun.cn/info#page=about",
        "title": "关于AcFun弹幕视频网",
        "subtilte": "About Us",
        "content": [
            "AcFun弹幕视频网隶属于北京弹幕网络科技有限公司，"
            "是中国最具影响力的弹幕视频平台，"
            "也是全球最早上线的弹幕视频网站之一。"
            "“AcFun”原取意于“Anime Comic Fun”。"
            "自2007年6月6日成立以来，AcFun历经几年努力，"
            "从最初单一的视频站发展为现在的综合性弹幕视频网站，"
            "目前已是国内弹幕视频行业的领军品牌。",
            "AcFun从创立之初就坚持以“天下漫友是一家”为主旨，"
            "以“认真你就输了”为文化导向，倡导轻松欢快的亚文化。"
            "在几年中吸引了无数深爱宅文化的观众，"
            "也诞生了难以计数的知名原创视频作者。"
            "几年中由AcFun推广的无数优秀视频作品，"
            "深刻影响和改变了众多宅文化爱好者，"
            "它们中的大多数现已经成为网络经典。",
            "让更多人融入到弹幕视频的互动中去，"
            "让更多人理解宅文化的魅力所在，"
            "这就是几年来AcFun一直孜孜不倦追求的目标。"
            "随着时代变迁，AcFun也在不断进步和革新，"
            "以崭新的面貌，为所有热爱宅文化的观众们带来更完美的视听享受。",
        ]
    }
    contact = {
        "url": "https://www.acfun.cn/info#page=contact",
        "title": "联系我们",
        "subtilte": "Contact Us",
    }
    agreement = {
        "url": "https://www.acfun.cn/info#page=agreement",
        "title": "AcFun软件许可用户服务协议",
        "subtilte": "Agreement",
    }
    privacy = {
        "url": "https://www.acfun.cn/info#page=privacy",
        "title": "隐私权保护政策",
        "subtilte": "privacy",
    }
    children_privacy = {
        "url": "https://www.acfun.cn/info#page=children-privacy",
        "title": "儿童个人信息保护规则及监护人须知",
        "subtilte": "Children's Privacy",
    }
    children_guard = {
        "url": "https://www.acfun.cn/info#page=children-guard",
        "title": "儿童守护协议及监护人须知",
        "subtilte": "Children's Guard",
    }
    experience = {
        "url": "https://www.acfun.cn/info#page=experience",
        "title": "等级系统说明",
        "subtilte": "Experience System",
        "content": [
            "https://cdn.aixifan.com/dotnet/20130418/project/info/style/image/experience-1.jpg",
            "https://cdn.aixifan.com/dotnet/20130418/project/info/style/image/experience-2-2.jpg",
            "https://cdn.aixifan.com/dotnet/20130418/project/info/style/image/experience-3.png"
        ]
    }
    limit = {
        "url": "https://www.acfun.cn/info#page=limit",
        "title": "会员特权说明",
        "subtilte": "Experience System",
        "content": [
            "https://ali-imgs.acfun.cn/udata/pkg/acfun/member_level_desc.png"
        ]
    }


class AcReport:
    """举报与反馈：提交侵权举报与意见反馈（静态方法，使用 httpx 直连）。"""
    referer = "https://www.acfun.cn/infringementreport"
    complaint_doc = "https://cdn.aixifan.com/downloads/AcFun%E4%B8%BE%E6%8A%A5%E7%94%B3%E8%AF%89%E8%A1%A8.doc"
    email = "ac-report@kuaishou.com"

    @staticmethod
    def submit(url: str, rtype: str, rid: str, uid: str, crime: str, proof: str, description: str):
        """提交资源举报；校验资源类型、举报编号、uid 与文本长度后返回是否成功。"""
        if int(rtype) not in (1, 2, 3, 4, 5, 6, 8, 10):
            raise ValueError(f"rtype 不在允许范围: {rtype!r}")
        crimes = ['色情', '血腥', '暴力', '猎奇', '政治', '辱骂', '广告', '挖坟', '剧透', '其他',
                  '话题不符', '少儿不宜', '未成年不良信息']
        if int(crime) not in range(1, len(crimes) + 1):
            raise ValueError(f"crime 编号无效: {crime!r}")
        uid = str(uid)
        if not uid.isdigit():
            raise ValueError("uid 须为数字字符串")
        if len(url) < 5:
            raise ValueError("url 长度过短")
        if len(proof) < 5:
            raise ValueError("proof 长度过短")
        if len(description) < 5:
            raise ValueError("description 长度过短")
        form = {
            "url": url,
            "resourceId": rid,
            "resourceType": rtype,
            "defendantUserId": uid,
            "crime": crime,
            "proof": proof,
            "description": description,
        }
        api_req = httpx.post(AcSource.apis['report'], data=form, timeout=10)
        return api_req.json().get("result") == 0

    @staticmethod
    def feedback(title: str, content: str, tel: str):
        """提交意见反馈（标题、内容、11 位手机号），成功返回 True。"""
        if len(title) < 5:
            raise ValueError("title 长度过短")
        if len(content) < 5:
            raise ValueError("content 长度过短")
        if len(tel) != 11:
            raise ValueError("tel 须为 11 位")
        form = {"title": title, "content": content, "tel": tel}
        api_req = httpx.post(AcSource.apis['feedback'], data=form, timeout=10)
        return api_req.json().get("result") == 0


class AcAcademy:
    """阿普学院：学院素材与讲师列表。"""
    referer = "https://member.acfun.cn/academy"
    banner = "https://static.yximgs.com/udata/pkg/acfun-fe/up.cd94ec8275ced105.png"
    background = "https://tx2.a.kwimgs.com/udata/pkg/acfun/bg.e4bb289f.png"
    question_image = "https://tx2.a.kwimgs.com/udata/pkg/acfun/qadayi.b87cd018.png"
    answer_image = "https://tx2.a.kwimgs.com/udata/pkg/acfun/pc.5b40a899.png"

    acer_class = [
        {
            "resourceType": 2,
            "resourceId": 11772415,
            "title": "「萌新UP入门教程」第一期：迈出创作之路第一步",
            "coverUrl": "https://imgs.aixifan.com/voUp9bcRrP-yaURNn-FNZZRb-JvAJVj-NBZ3Un.jpg",
        },
        {
            "resourceType": 2,
            "resourceId": 11808491,
            "title": "「萌新UP入门教程」第二期：如何选择分区？",
            "coverUrl": "https://imgs.aixifan.com/S6aSTGHCo0-ny2mqe-aiuaM3-BZfMna-ArAVbi.jpg",
        },
        {
            "resourceType": 2,
            "resourceId": 11836309,
            "title": "「萌新UP入门教程」第三期：用户中心内有乾坤",
            "coverUrl": "https://imgs.aixifan.com/kicNLtKNf1-7B73Az-EbUjYj-2eYbYv-BBVnYb.jpg",
        },
        {
            "resourceType": 2,
            "resourceId": 11836337,
            "title": "「萌新UP入门教程」第四期：香蕉的秘密",
            "coverUrl": "https://imgs.aixifan.com/JxHjqEDGrs-BBRf2m-InEvqu-iANFBz-bqa6ba.jpg",
        },
        {
            "resourceType": 2,
            "resourceId": 11836377,
            "title": "「萌新UP入门教程」第五期：阿普学院是什么组织？",
            "coverUrl": "https://imgs.aixifan.com/YJaQxr4JHu-Q7jyE3-32y6bm-yyEbEb-E7viie.jpg",
        },
        {
            "resourceType": 2,
            "resourceId": 11836385,
            "title": "「萌新UP入门教程」第六期：审核二三事",
            "coverUrl": "https://imgs.aixifan.com/V5eSIu1M7m-aaEJnu-UBn67r-AvIryu-3URjqq.jpg",
        },
    ]

    @staticmethod
    def acer_teacher():
        """获取学院讲师列表。"""
        form = {"courseType": "2", "pageSize": 40, "page": 1}
        api_req = httpx.post(AcSource.apis['academy_tea'], data=form, timeout=10)
        api_data = api_req.json()
        return api_data.get("teacherList")


class AcDownload:
    """客户端与工具下载：表情包、Android/iOS 客户端、直播伴侣等下载地址。"""
    _app_page_raw = None

    def __init__(self, acer):
        self.acer = acer

    @property
    def referer(self):
        """App 下载页地址。"""
        return f"{AcSource.routes['app']}"

    def _app_page_obj(self):
        if self._app_page_raw is None:
            page_req = self.acer._request("GET", AcSource.routes['app'])
            self._app_page_raw = Bs(page_req.text, 'lxml')
        return self._app_page_raw

    def emots(self):
        """获取网页端表情包下载信息列表。"""
        urls = list()
        emot_page = self.acer._request("GET", AcSource.routes['emot'])
        emot_obj = Bs(emot_page.text, 'lxml')
        for item in emot_obj.select('.emot-download'):
            title = item.select_one(".emot-name").text
            url = item.select_one("a.download-btn").attrs['href']
            details = item.select_one(".emot-detail-top")
            images = list()
            if details:
                for img in details.select('img'):
                    images.append(f"{AcSource.scheme}:{img.attrs['src']}")
            urls.append({'title': title, 'url': f"{AcSource.scheme}:{url}", 'details': images})
        return urls

    def Android_apk(self):
        """获取 Android 客户端 APK 下载地址。"""
        api_req = self.acer._request("GET", AcSource.apis['app_download'])
        api_data = api_req.json()
        return api_data.get('url')

    def iOS_link(self):
        """获取 iOS 客户端下载链接。"""
        ios_link = self._app_page_obj().select_one(".app-info .download a.ios")
        return ios_link.attrs['href']

    def LiveMate_win(self):
        """获取直播伴侣 Windows 版下载链接。"""
        win_link = self._app_page_obj().select_one('.zbbl-info .download a.win')
        return win_link.attrs['href']

    def VirtualView_win(self):
        """获取虚拟主播工具 Windows 版及 PSD 下载链接。"""
        win_link = self._app_page_obj().select_one('.mbzs-info .download a.win')
        psd_link = self._app_page_obj().select_one('.mbzs-info .dis a.download-psd')
        return win_link.attrs['href'], psd_link.attrs['href']

    def FaceCatcher_win(self):
        """获取 FaceCatcher 下载链接与 PSD 链接。"""
        api_res = self.acer._request("POST", AcSource.apis['face_catcher'], headers={
            "referer": "https://www.acfun.cn/face-catcher",
            "origin": "https://www.acfun.cn"
        })
        api_data = api_res.json()
        return api_data['downloadUrl'], api_data['psdUrl']

    def emot_zips(self):
        """获取表情包 ZIP 下载列表。"""
        urls = list()
        api_res = self.acer._request("POST", AcSource.apis['emot'], headers={
            "referer": "https://www.acfun.cn/info/",
            "origin": "https://www.acfun.cn"
        })
        api_data = api_res.json()
        for em in api_data['emotionPackageList']:
            if em['downloadUrl']:
                urls.append({'url': em['downloadUrl'], 'filename': f"{em['name']}.zip"})
        return urls


class AcLab:
    """实验室页面：主题列表、历史记录与放映室对象。"""
    page_obj = None
    screen_room = None

    def __init__(self, acer):
        self.acer = acer
        self.page_obj = None
        self.subjects = {}
        self.history = []
        self.screen_room = None
        self.loading()

    @property
    def referer(self):
        """实验室首页地址。"""
        return f"{AcSource.routes['lab_index']}"

    def loading(self):
        """抓取实验室页面，解析主题与历史记录并创建放映室对象。"""
        page_req = self.acer._request("GET", self.referer)
        self.page_obj = Bs(page_req.text, 'lxml')
        for link in self.page_obj.select(".main .list a"):
            self.subjects[link.text.strip()] = link.attrs['href']
        for item in self.page_obj.select(".main .his > div"):
            item_date = item.select_one(".his-date")
            if item_date is None:
                continue
            item_title = item.select_one(".his-title")
            item_des = item.select_one(".his-des")
            self.history.append({
                "date": item_date,
                "title": item_title,
                "des": item_des
            })
        self.screen_room = AcScreeningRoom(self.acer)


class AcScreeningRoom:
    """放映室：解析放映单并获取对应视频播放项。"""
    page_obj = None
    raw_data = None

    def __init__(self, acer):
        self.acer = acer
        self.loading()

    @property
    def referer(self):
        """放映室页面地址。"""
        return f"{AcSource.routes['lab_screening']}"

    def loading(self):
        """抓取放映室页面并解析各放映单数据。"""
        page_req = self.acer._request("GET", self.referer)
        self.page_obj = Bs(page_req.text, 'lxml')
        page_script = self.page_obj.select_one(".main script").text.strip()
        page_script = page_script.replace("window.dataMap = ", "")
        page_data = json.loads(page_script)
        self.raw_data = dict()
        for item in self.page_obj.select(".sublist a"):
            link = item.attrs['href']
            if link == "#":
                continue
            name = item.select_one("div").text.strip()
            item_id = int(link.split('/')[-1])
            item_data = page_data[item_id - 1]
            self.raw_data.update({item_data['key']: {
                "name": name,
                "key": item_data['key'],
                "id": item_id,
                "list": item_data['list']
            }})

    def _get_data_from_api(self, rtype, rid, vid) -> dict | None:
        param = {
            "resourceId": rid,
            "resourceType": rtype,
            "videoId": vid
        }
        api_req = self.acer._request("GET", AcSource.apis['video_ksplay'], params=param)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise TingBuDong(f"screening video_ksplay result={api_data.get('result')!r}")
        return api_data.get("playInfo")

    def get_video(self, key: str, num: int):
        """按放映单 key 与序号获取 VideoItem。"""
        if not isinstance(self.raw_data, dict) or key not in self.raw_data:
            raise KeyError(f"未知放映单 key: {key!r}")
        main_data = self.raw_data[key]
        if num not in range(len(main_data['list'])):
            raise IndexError(f"序号越界: {num!r}，列表长 {len(main_data['list'])}")
        item_data = main_data['list'][num]
        if "bangumiId" in item_data:
            parent = self.acer.acfun.resource(1, item_data['bangumiId'])
        else:
            parent = self.acer.acfun.resource(2, item_data['contentId'])
        if parent.is_404 is True:
            parent.is_404 = False
            parent.raw_data['data'] = {"bangumiTitle": main_data['name']}
            parent.raw_data['list'] = main_data['list']
        sub_title = self.raw_data[key]['list'][num]['title']
        return VideoItem(self.acer, item_data['videoId'], sub_title, parent.referer, parent)
