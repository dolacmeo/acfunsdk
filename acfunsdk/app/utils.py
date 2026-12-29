# coding=utf-8
"""AcFun APP 接口签名相关调研记录与注释（未实现具体请求逻辑）。"""

__author__ = 'dolacmeo'

# 未解决快手加密算法
# 涉及到未知参数：
#     header : sign
#     form   : __NS_sig3

# https://github.com/KwaiSocial/KwaiSDK-Demo-Android
# https://github.com/KwaiSocial/KwaiSDK-Demo-Android/blob/de2610ebb975a875eb44b99d8ed9bae2639a32df/app/src/main/java/com/kwai/opensdk/demo/GenSignatureFragment.java

# http://www.javashuo.com/article/p-kphuqeya-km.html
# https://github.com/skygxsky/kuaishou_sig_crack/blob/main/Sig_crack.py
# https://www.csdn.net/tags/OtDaYg0sMTk4MC1ibG9n.html



# app_version = "6.63.0.1240"
# phone_band = "Xiaomi"
# phone_type = "MI 9 Transparent Edition"

# app_header = {
#     "Connection": "keep-alive",
#     "random": str(uuid.uuid4()),
#     "deviceType": "1",
#     "isChildPattern": "false",
#     "appVersion": app_version,
#     "mod": f"{phone_band}({phone_type})",
#     "gid": "",
#     "productId": "2000",
#     "isp": "UNKNOWN",
#     "language": "zh-cn",
#     "User-Agent": f"acvideo core/{app_version}({phone_band};{phone_type};11) aegon/1.39.2-curl",
#     "resolution": "1080x2340",
#     "uuid": str(uuid.uuid4()),
#     "ramdom_id": str(uuid.uuid4()),
#     "market": "oppo",
#     "requestTime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.123"),
#     "npr": "0",
#     "url_page": "",
#     "acPlatform": "ANDROID_PHONE",
#     "tag": "0",
#     "udid": "69590881-c9f4-37e2-bac4-b14de878e207",
#     "net": "WIFI",
#     "Content-Type": "application/json; charset=UTF-8",
#     # "sign": "123",
#     "token": "",
#     "Accept-Encoding": "gzip, deflate, br",
#     "X-Client-Info": f"model={phone_type};os=Android;nae-score=-1;network=WIFI;",
# }

# app_param = {
#     "market": "oppo",
#     "product": "ACFUN_APP",
#     "sys_version": 11,
#     "app_version": app_version,
#     "boardPlatform": "msmnile",
#     "sys_name": "android",
#     "socName": "Qualcomm%20Snapdragon%2081150",
#     "appMode": 0,
#     "did": "69590881-c9f4-37e2-bac4-b14de878e207",
# }

if __name__ == '__main__':
    pass
