import json

from datapilot.llm import LLMClient
from datapilot.tools.schemas import TOOLS
from datapilot.tools.registry import execute_tool


class DataPilotAgent:

    def __init__(self):
        """初始化 Agent。"""

        self.llm = LLMClient()

        # 最大历史对话轮数
        self.max_history_turns = 5

        # 单个问题的最大执行轮数
        self.max_steps = 5

        # 系统提示词
        self.system_prompt = (
            "你是 DataPilot，一个专业的电商数据分析助手。"
            "涉及具体销售数据时，必须调用工具获取数据，"
            "或使用当前对话中已经获得的工具结果。"
            "结合历史对话理解用户的追问。"
            "禁止编造数据，金额单位为人民币元。"
            "如果现有工具无法获取所需数据，请明确说明。"
        )

        # 初始化对话历史
        self.messages = [
            {
                "role": "system",
                "content": self.system_prompt
            }
        ]

    def clear_memory(self):
        """清空对话历史，保留系统提示词。"""

        self.messages = [
            {
                "role": "system",
                "content": self.system_prompt
            }
        ]

    def _trim_memory(self):
        """使用滑动窗口保留最近若干轮完整对话。"""

        user_indices = []

        # 找到所有用户消息的位置
        for index, message in enumerate(self.messages):

            if isinstance(message, dict):
                role = message["role"]
            else:
                role = message.role

            if role == "user":
                user_indices.append(index)

        # 超过最大历史轮数时裁剪记忆
        if len(user_indices) > self.max_history_turns:

            start_index = user_indices[-self.max_history_turns]

            # 保留系统提示词和最近的完整对话
            self.messages = [
                self.messages[0],
                *self.messages[start_index:]
            ]

    def run(self, user_input: str) -> str:
        """执行 Agent 的完整任务流程。"""

        # 添加用户消息
        self.messages.append({
            "role": "user",
            "content": user_input
        })

        # 裁剪历史记忆
        self._trim_memory()

        # 调试信息
        print(f"\n当前消息数量：{len(self.messages)}")

        # Agent 核心循环
        for step in range(self.max_steps):

            print(f"\n===== 第 {step + 1} 轮 =====")

            # 调用大模型
            message = self.llm.chat_with_tools(
                messages=self.messages,
                tools=TOOLS
            )

            # 保存模型返回的消息
            self.messages.append(message)

            # 如果不需要调用工具，返回最终回答
            if not message.tool_calls:
                return message.content or "未获得有效回答。"

            # 遍历并执行模型请求的工具
            for tool_call in message.tool_calls:

                tool_name = tool_call.function.name

                print(f"调用工具：{tool_name}")

                try:
                    # 解析工具参数
                    arguments = json.loads(
                        tool_call.function.arguments
                    )

                    print(f"工具参数：{arguments}")

                    # 执行工具
                    result = execute_tool(
                        tool_name,
                        arguments
                    )

                    print(f"执行结果：{result}")

                except (ValueError, TypeError) as e:

                    result = {"error": str(e)}

                    print(f"工具执行失败：{e}")

                # 将工具执行结果加入上下文
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(
                        result,
                        ensure_ascii=False
                    )
                })

        return "已达到最大执行轮数，请尝试简化问题。"


if __name__ == "__main__":

    agent = DataPilotAgent()

    print("=" * 50)
    print("欢迎使用 DataPilot 智能数据分析助手")
    print("输入 exit 退出程序")
    print("输入 clear 清空对话记忆")
    print("=" * 50)

    # 多轮对话循环
    while True:

        question = input("\n用户：").strip()

        # 退出程序
        if question.lower() == "exit":
            print("已退出 DataPilot")
            break

        # 清空记忆
        if question.lower() == "clear":
            agent.clear_memory()
            print("对话记忆已清空")
            continue

        # 忽略空输入
        if not question:
            continue

        # 执行 Agent
        answer = agent.run(question)

        print(f"\nAgent 回答：{answer}")