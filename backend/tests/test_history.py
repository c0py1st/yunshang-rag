"""services.history：render_history 纯函数（历史窗口渲染）。"""
from app.core.models import ChatMessage
from app.services.history import render_history


def _msg(role, content, seq=1):
    return ChatMessage(id=seq, session_id=1, role=role, content=content, seq=seq)


class TestRenderHistory:
    def test_renders_user_and_assistant(self):
        msgs = [_msg("user", "手环多少钱？", 1), _msg("assistant", "289元[1]", 2)]
        out = render_history(msgs)
        assert out == "用户: 手环多少钱？\n客服: 289元[1]"

    def test_reverse_order_newest_last(self):
        msgs = [_msg("user", "第一句", 1), _msg("assistant", "第二句", 2), _msg("user", "第三句", 3)]
        out = render_history(msgs)
        lines = out.split("\n")
        assert lines[0].startswith("用户: 第一句")
        assert lines[-1].startswith("用户: 第三句")

    def test_empty(self):
        assert render_history([]) == ""

    def test_max_chars_truncation(self):
        msgs = [_msg("user", "内容" * 60, 1), _msg("assistant", "回复" * 60, 2)]
        out = render_history(msgs, max_chars=50)  # 全部超长，只保留最近一条的截断
        assert len(out) <= 50 + 8  # 加角色前缀
