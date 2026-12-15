"""Passive inventory of visible UI. Never submit a form or retain business text."""
import re


# Only collect vocabulary from this fixed list, never arbitrary DOM text or field values.
ACTIONS = ("提交", "保存", "同意", "驳回", "撤回", "作废", "取消", "关闭", "删除",
           "导入", "导出", "筛选", "查询", "重置", "退款", "退回", "下一页",
           "submit", "save", "approve", "reject", "export", "import", "cancel", "reset")


def observe(page):
    return page.evaluate("""words => {
      const visible = el => el.getClientRects().length &&
        getComputedStyle(el).visibility !== 'hidden';
      const actions = new Set();
      let total = 0;
      for (const e of document.querySelectorAll('button,a[href],[role=button],input[type=submit]')) {
        if (!visible(e)) continue;
        total++;
        const text = (e.getAttribute('aria-label') || e.innerText || '').trim().toLowerCase();
        for (const word of words) if (text === word) actions.add(word);
      }
      return {buttons:total, actions:[...actions].sort(),
              fields:[...document.querySelectorAll('input,textarea,select')].filter(visible).length,
              tables:[...document.querySelectorAll('table,[role=grid]')].filter(visible).length};
    }""", list(ACTIONS))


def clicked(locator):
    text = locator.evaluate("""e => (e.getAttribute('aria-label') ||
                                    e.innerText || '').trim().toLowerCase()""")
    return text if text in ACTIONS else None


def infer(name):
    """Suggest methods from business names alone. Review or override before testing."""
    rules = [
        ("login", r"登录|登录页|登录验证|sign.in|login"),
        ("import", r"导入|上传|import|upload"),
        ("inventory", r"库存|出库|入库|仓储|stock|inventory"),
        ("finance", r"财务|付款|报销|退款|支付|金额|payment|refund|finance"),
        ("report", r"报表|统计表|report"),
        ("dashboard", r"看板|仪表盘|dashboard"),
        ("approval", r"审批|会签|审签|approval"),
        ("form", r"表单|申请|填报|登记|form|application"),
    ]
    return [kind for kind, regex in rules if re.search(regex, name, re.I)] or ["general"]
