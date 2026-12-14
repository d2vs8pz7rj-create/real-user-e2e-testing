"""Browser sessions for explicit, single-origin staging tests."""
import os
import re
from urllib.parse import urlsplit
from playwright.sync_api import expect


class Blocked(Exception):
    pass


def canonical(url):
    u = urlsplit(url)
    if (u.scheme not in ("http", "https") or not u.hostname or
            u.username is not None or u.password is not None or
            "\\" in url or any(x.isspace() for x in url)):
        raise ValueError("Invalid site")
    return u.scheme, u.hostname, u.port or (443 if u.scheme == "https" else 80)


def base(url):
    canonical(url)
    if urlsplit(url).path not in ("", "/") or "?" in url or "#" in url:
        raise ValueError("Supply an origin, without login path or query")
    return url.rstrip("/")


def credentials(account):
    if "xlsx" in account:
        import openpyxl
        spec = account["xlsx"]
        path = os.environ.get(spec["file_env"])
        if not path:
            raise Blocked("缺少本地工作簿")
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            ws = book[spec["sheet"]]
            if ws[spec["status_cell"]].value != spec["enabled"]:
                raise Blocked("该行账号未启用")
            user = ws[spec["user_cell"]].value
            secret = ws[spec["password_cell"]].value
        finally:
            book.close()
    else:
        user = os.environ.get(account["user_env"])
        secret = os.environ.get(account["password_env"])
    if not all(isinstance(x, str) and x.strip() and
               not re.search(r"未确认|需重置|未核实|unknown", x, re.I)
               for x in (user, secret)):
        raise Blocked("缺少可用的账号或凭据")
    return user, secret


def target(page, selector):
    if isinstance(selector, str):
        return page.locator(selector)
    if "role" in selector:
        return page.get_by_role(selector["role"], name=selector["name"], exact=True)
    if "label" in selector:
        return page.get_by_label(selector["label"], exact=True)
    return page.get_by_text(selector["text"], exact=True)


class Sessions:
    def __init__(self, browser, config):
        self.browser = browser
        self.config = config
        self.site = base(config["origin"])
        self.pages = {}
        self.unavailable = set()
        self.users = set()
        self.timeout = config.get("timeout_ms", 6000)

    def route(self, route):
        try:
            allowed = canonical(route.request.url) == canonical(self.site)
        except ValueError:
            allowed = False
        if allowed:
            route.continue_()
        else:
            route.abort()

    def require_origin(self, page):
        if canonical(page.url) != canonical(self.site):
            raise Blocked("页面已离开指定环境")

    def goto(self, page, path):
        if not path.startswith("/") or path.startswith("//") or "\\" in path:
            raise Blocked("只支持站内路径")
        response = page.goto(self.site + path, wait_until="domcontentloaded")
        self.require_origin(page)
        if not response or not response.ok:
            raise Blocked("页面访问未成功")

    def page(self, actor):
        if actor in self.unavailable:
            raise Blocked("该角色本轮登录已失败，不再尝试")
        account = self.config["actors"][actor]
        if actor not in self.pages:
            self.unavailable.add(actor)
            user, secret = credentials(account)
            if user.casefold() in self.users:
                raise Blocked("不同角色绑定了同一登录账号")
            self.users.add(user.casefold())
            ctx = self.browser.new_context(service_workers="block", accept_downloads=False)
            ctx.route("**/*", self.route)
            ctx.route_web_socket("**/*", lambda socket: socket.close())
            page = ctx.new_page()
            page.set_default_timeout(self.timeout)
            login = self.config["login"]
            self.goto(page, login["path"])
            target(page, login["user"]).fill(user)
            self.require_origin(page)
            target(page, login["password"]).fill(secret)
            self.require_origin(page)
            target(page, login["submit"]).click()
            self.pages[actor] = page
        page = self.pages[actor]
        try:
            expect(target(page, account["identity"])).to_have_text(
                account["badge"], timeout=self.timeout
            )
            self.require_origin(page)
        except Exception:
            self.unavailable.add(actor)
            raise Blocked("无法确认登录身份或会话已失效") from None
        self.unavailable.discard(actor)
        return page
