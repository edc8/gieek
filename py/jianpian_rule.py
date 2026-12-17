# -*- coding: utf-8 -*-
"""
荐片播放器规则配置
来源：用户提供的 JSON
"""

config = {
    "rules": [
        {
            "action": "body",
            "matchField": "",
            "field": "",
            "value": 'vip_end":"2050\\/11\\/11"',
            "matchValue": 'vip_end":".*?"',
            "destiontion": "response",
            "isRegex": True,
        }
    ],
    "enabled": False,
    "isReadOnly": False,
    "name": "荐片播放器 专治迅雷被封链接 解锁会员 A+",
    "locations": [
        {
            "method": "",
            "scheme": "http",
            "enabled": True,
            "port": 80,
            "query": "",
            "host": "api2.rinhome.com",
            "path": "/*api/vUser*",
        }
    ],
    "description": "下载地址，https://jianpian.com/",
}


if __name__ == "__main__":
    import json

    print(json.dumps(config, ensure_ascii=False, indent=2))
