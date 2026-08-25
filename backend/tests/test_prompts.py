"""rag.prompts：提示词模板渲染。"""
from app.rag.prompts import PROMPT, SUMMARY_PROMPT


class TestPrompt:
    def test_invoke_fills_all_variables(self):
        value = PROMPT.invoke({
            "context": "【1】小米手环9 NFC版，价格 289 元。",
            "summary": "用户询问手环价格",
            "history": "用户: 多少钱?\n客服: 请查知识库。",
            "question": "小米手环9多少钱?",
            "n": 3,
        })
        msgs = value.to_messages()
        system = msgs[0].content
        assert "【知识库内容】" in system
        assert "【1】小米手环9 NFC版" in system
        assert "【历史对话摘要】" in system and "用户询问手环价格" in system
        assert "【最近对话】" in system and "多少钱?" in system
        # {n} 被替换为上下文条目数
        assert "【1】~【3】" in system
        assert msgs[1].content == "小米手环9多少钱?"

    def test_missing_knowledge_honest_requirement(self):
        value = PROMPT.invoke({
            "context": "", "summary": "无", "history": "无",
            "question": "能炒菜吗？", "n": 0,
        })
        system = value.to_messages()[0].content
        # 防幻觉规则存在：未找到需诚实回答
        assert "未在知识库中找到相关信息" in system


class TestSummaryPrompt:
    def test_summary_prompt_limits_chars(self):
        text = SUMMARY_PROMPT.format(max_chars=200, history="用户: 手环多少钱")
        assert "200" in text
        assert "手环多少钱" in text
