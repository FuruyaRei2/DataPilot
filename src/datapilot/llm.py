from openai import OpenAI

from datapilot.config import Config


class LLMClient:
    def __init__(self):
        self.client = OpenAI(
            api_key=Config.LLM_API_KEY,
            base_url=Config.LLM_BASE_URL,
            timeout=45,
            max_retries=1,
        )

    def chat(self, prompt: str) -> str:
        """普通对话。"""

        response = self.client.chat.completions.create(
            model=Config.LLM_MODEL,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

        return response.choices[0].message.content or ""

    def chat_with_tools(self, messages: list, tools: list):
        """支持工具调用的对话。"""

        response = self.client.chat.completions.create(
            model=Config.LLM_MODEL,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            extra_body={
                "thinking": {"type": "disabled"}
            }
        )

        return response.choices[0].message