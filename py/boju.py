                m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)', page, re.I)
                if m:
                    desc = self._clean(m.group(1))
                # 提取页面上明确可见的播放链接，不猜测隐藏接口。
                links = []
                for a in self._soup_links(page):
                    href = self._abs(a.get("href", ""))
                    text = self._clean(a.get("text", ""))
                    if re.search(r"\.(m3u8|mp4|mpd|flv)(?:$|\?)", href, re.I):
                        links.append((text or "播放", href))
                if not links:
                    # 播放页入口链接作为待解析地址，TVBox 默认解析器继续处理。
                    for a in self._soup_links(page):
                        href = self._abs(a.get("href", ""))
                        text = self._clean(a.get("text", ""))
                        if text and any(x in text for x in ("播放", "线路", "正片")) and href != url:
                            links.append((text, href))
                play_from = "播剧网"
                play_url = "#".join(n + "$" + u for n, u in links) if links else "正片$" + url
                result.append({
                    "vod_id": url, "vod_name": title, "vod_pic": pic,
                    "vod_content": desc, "vod_remarks": "",
                    "vod_play_from": play_from, "vod_play_url": play_url
                })
            except Exception as e:
                self.last_error = str(e)
        return {"list": result}

    def playerContent(self, flag, id, vipFlags):
        url = self._abs(str(id))
        if re.search(r"\.(m3u8|mp4|mpd|flv)(?:$|\?)", url, re.I):
            return {"parse": 0, "playUrl": "", "url": url, "header": dict(self.headers)}
        return {"parse": 1, "playUrl": "", "url": url, "header": dict(self.headers)}

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|mpd|flv)(?:$|\?)", str(url), re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, params):
        return [404, "text/plain", "Not Found"]

    def action(self, action):
        return ""

    def destroy(self):
        return None
