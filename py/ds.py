            videos = []
        filters = {cid: self._filters_for(cid) for cid, _ in MAIN_CATEGORIES} if filter else {}
        return {"class": classes, "filters": filters, "list": videos}

    def homeVideoContent(self, *args, **kwargs):
        try:
            source, _ = self._get("/")
            return {"list": self._find_cards(source)}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg="1", filter=False, extend=None, *args, **kwargs):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        ext = extend if isinstance(extend, dict) else {}
        # 某些壳将筛选值放在 filter 参数中。
        if isinstance(filter, dict):
            ext.update(filter)
        if not ext and page == 1:
            path = "/dsshiyitp/%s.html" % quote(str(tid), safe="")
        else:
            path = self._make_category_url(tid, page, ext)
        try:
            source, _ = self._get(path)
            items = self._find_cards(source)
            pagecount = self._page_info(source, page)
            actual_limit = len(items) or PAGE_SIZE
            return {"page": page, "pagecount": max(page, pagecount), "limit": actual_limit,
                    "total": actual_limit * max(page, pagecount), "list": items}
        except Exception as e:
            return {"page": page, "pagecount": page, "limit": PAGE_SIZE, "total": 0, "list": [], "msg": _text(e)}

    def searchContent(self, key, *args, **kwargs):
        # 兼容 (key, quick, pg) 与 (key, pg, quick) 两类壳签名。
        quick = kwargs.get("quick", False)
        pg = kwargs.get("pg", kwargs.get("page", "1"))
        if len(args) == 1:
            if isinstance(args[0], (int, str)) and str(args[0]).isdigit():
                pg = args[0]
            else:
                quick = args[0]
        elif len(args) >= 2:
            if isinstance(args[0], (int, str)) and str(args[0]).isdigit():
                pg, quick = args[0], args[1]
            else:
                quick, pg = args[0], args[1]
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        keyword = _text(key)
        if not keyword:
            return {"page": page, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}
        try:
            if self._search_form is None:
                home, _ = self._get("/")
                self._discover_search_form(home)
