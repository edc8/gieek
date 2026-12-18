        try:
            if float(dur) <= 1.2 and ("ad" in low or "gg" in low):
                return True
        except Exception:
            pass
        return False

    def _clean_m3u8(self, body, base):
        """解析 m3u8：主列表递归改写绝对地址，媒体列表剔除广告段并重排序号"""
        lines = body.replace("\r", "").split("\n")
        out = []
        is_master = "#EXT-X-STREAM-INF" in body or "#EXT-X-MEDIA:" in body

        i = 0
        n = len(lines)
        pending_dur = None
        removed = 0

        while i < n:
            line = lines[i].strip()
            if not line:
                i += 1
                continue

            if line.startswith("#EXTINF:"):
                pending_dur = line.split(":", 1)[1].split(",")[0].strip()
                out.append(line)
                i += 1
                continue

            if line.startswith("#"):
                if line.startswith("#EXT-X-MEDIA-SEQUENCE") and not is_master:
                    out.append("#EXT-X-MEDIA-SEQUENCE:0")
                else:
                    out.append(line)
                i += 1
                continue

            # URI 行
            absu = urljoin(base, line)
            if not is_master and pending_dur is not None and self._is_ad_segment(absu, pending_dur):
                if out and out[-1].startswith("#EXTINF:"):
                    out.pop()
                removed += 1
                pending_dur = None
                i += 1
                continue

            out.append(absu)
            pending_dur = None
            i += 1

        if removed:
            print("[飞快TV] 已剔除广告分片 %d 个" % removed)

        # 末尾补结束标记
        res = "\n".join(out)
        if not is_master and "#EXT-X-ENDLIST" not in res:
            res += "\n#EXT-X-ENDLIST"
