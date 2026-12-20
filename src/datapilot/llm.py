from openai import OpenAI
from datapilot.config import Config


class LLMClient:
    def __init__(self):
        self.client = OpenAI(
            api_key=Config.LLM_API_KEY,
            base_url=Config.LLM_BASE_URL
        )

    def chat(self, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

        return response.choices[0].message.content

if __name__ == "__main__":
    llm = LLMClient()
    print("正在请求 DeepSeek…", flush=True)
    result = llm.chat("你好，请简单介绍一下你自己")
    print(result)
