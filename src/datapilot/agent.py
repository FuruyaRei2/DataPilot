import json

from datapilot.llm import LLMClient
from datapilot.tools.schemas import TOOLS
from datapilot.tools.registry import execute_tool


class DataPilotAgent:

    def __init__(self):
        self.llm = LLMClient()

    def run(self, user_input: str) -> str:
        """执行 Agent 的完整任务流程。"""

        messages = [
            {
                "role": "system",
                "content": (
                    "你是 DataPilot，一个专业的电商数据分析助手。"
                    "涉及具体销售数据时，必须调用提供的工具。"
                    "根据工具返回的真实数据回答用户问题。"
                    "禁止编造数据，金额单位为人民币元。"
                )
            },
            {
                "role": "user",
                "content": user_input
            }
        ]

        max_steps = 5

        for step in range(max_steps):

            print(f"\n===== 第 {step + 1} 轮 =====")

            message = self.llm.chat_with_tools(
                messages=messages,
                tools=TOOLS
            )

            # 如果模型不需要调用工具，返回最终回答
            if not message.tool_calls:
                return message.content or "未获得有效回答。"

            # 保存模型的工具调用请求
            messages.append(message)

            # 执行模型选择的工具
            for tool_call in message.tool_calls:

                tool_name = tool_call.function.name

                print(f"调用工具：{tool_name}")

                try:
                    arguments = json.loads(
                        tool_call.function.arguments
                    )

                    print(f"工具参数：{arguments}")

                    result = execute_tool(
                        tool_name,
                        arguments
                    )

                    print(f"执行结果：{result}")

                except (ValueError, TypeError) as e:
                    result = {"error": str(e)}
                    print(f"工具执行失败：{e}")

                # 将工具结果加入对话记录
                messages.append({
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

    question = input("请输入你的问题：")

    answer = agent.run(question)

    print(f"\nAgent 回答：{answer}")