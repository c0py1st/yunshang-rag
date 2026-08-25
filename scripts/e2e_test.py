"""端到端浏览器测试：登录 -> 问答(流式+引用) -> 会话管理 -> 管理页。

用法：backend/.venv/Scripts/python scripts/e2e_test.py
前置：后端已启动 http://127.0.0.1:8000 且已上传知识库文档
"""
import sys
import time
from pathlib import Path

# Windows GBK 控制台兼容
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8000"
RESULTS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok))
    print(f"{'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail else ""))


def login(page, username: str, password: str) -> None:
    page.goto(f"{BASE}/login")
    page.wait_for_load_state("networkidle")
    page.get_by_placeholder("用户名").fill(username)
    page.get_by_placeholder("密码").fill(password)
    page.get_by_role("button", name="登 录").click()
    page.wait_for_load_state("networkidle")


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        page = ctx.new_page()

        # ========== 1. 登录页加载 ==========
        page.goto(BASE)
        page.wait_for_load_state("networkidle")
        check("首页加载", "登录" in page.content() and "云商知识库" in page.content(), "登录页渲染")

        # ========== 2. 普通用户登录 -> 聊天页 ==========
        login(page, "zhangsan", "pass1234")
        page.wait_for_timeout(1500)
        check("普通用户登录进入聊天页", "云商知识库问答" in page.content(), "聊天页渲染")

        # ========== 3. 发起问答（流式 + 引用） ==========
        page.get_by_placeholder("请输入关于商品的问题", exact=False).fill("小米手环9 NFC版的价格是多少？支持NFC吗？")
        page.get_by_role("button", name="发送").click()
        # 等待回答完成（"发送"按钮恢复可用）
        page.wait_for_function(
            "() => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.includes('发送')); return b && !b.classList.contains('ant-btn-loading'); }",
            timeout=120000,
        )
        time.sleep(1.5)
        body = page.content()
        check("流式回答生成", "289元" in body, "回答包含价格 289 元")
        check("引用角标渲染", "[1]" in body, "回答含 [1] 角标")

        # ========== 4. 点击引用角标 -> 卡片弹出 ==========
        try:
            page.locator(".kb-cite-clickable").first.click()
            page.wait_for_timeout(800)
            pop = page.content()
            check("引用卡片弹出", "sample_products.xlsx" in pop and "小米手环9 NFC版" in pop, "卡片含来源文件与商品名")
            page.keyboard.press("Escape")
        except Exception as e:  # noqa: BLE001
            check("引用卡片弹出", False, str(e))

        page.screenshot(path="data/e2e_chat.png", full_page=False)
        print("  截图: data/e2e_chat.png")

        # ========== 5. 会话管理：新建/切换 ==========
        before_count = page.locator(".ant-list-item, [class*='cursor']").count()
        page.get_by_role("button", name="新建会话").click()
        page.wait_for_timeout(800)
        check("新建会话", page.locator("text=新会话").count() >= 1, "侧边栏出现新会话")
        # 切回原会话（ellipsis 截断，用 title 属性匹配）
        page.locator('[title^="小米手环9 NFC版的价格"]').first.click()
        page.wait_for_timeout(800)
        body = page.content()
        check("历史会话恢复", "289元" in body, "历史消息重新加载")

        # ========== 6. 管理员登录 -> 管理页 ==========
        page.goto(f"{BASE}/login")
        page.wait_for_load_state("networkidle")
        page.get_by_placeholder("用户名").fill("admin")
        page.get_by_placeholder("密码").fill("Admin@2026")
        page.get_by_role("button", name="登 录").click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)
        check("管理员进入知识库管理", "文档管理" in page.content() or "知识库管理" in page.content(), "管理页渲染")
        check("文档列表显示", "sample_products.xlsx" in page.content(), "文档列表含测试文档")
        page.screenshot(path="data/e2e_admin.png", full_page=False)
        print("  截图: data/e2e_admin.png")

        # ========== 7. 普通用户访问 /admin -> 403 守卫 ==========
        ctx.clear_cookies()
        login(page, "zhangsan", "pass1234")
        page.goto(f"{BASE}/admin")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)
        check("普通用户访问管理页被拦截", "403" in page.content() or "没有权限" in page.content(), "前端路由守卫生效")

        browser.close()

    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n===== E2E 结果: {len(RESULTS) - len(failed)}/{len(RESULTS)} 通过 =====")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
