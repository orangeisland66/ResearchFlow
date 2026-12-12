import time
from contextlib import nullcontext

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.exceptions import AppError
from app.models import ModelCall


class LLMService:
    """Provider 只处理生成；检索、数据库历史和编排均由上层负责。"""

    def __init__(self, user_id, run_id=None):
        self.user_id, self.run_id = user_id, run_id

    def stream(self, messages, purpose="answer"):
        settings = get_settings()
        started = time.perf_counter()
        input_tokens = output_tokens = 0
        status = "failed"
        observation = nullcontext()
        if settings.langfuse_enabled:
            from langfuse import get_client

            observation = get_client().start_as_current_observation(
                name=purpose, as_type="generation"
            )
        try:
            with observation:
                if settings.llm_provider == "demo":
                    # 离线模式只摘录证据，不能冒充真实模型分析。
                    evidence = messages[-1]["content"]
                    answer = "【离线演示：以下为检索证据摘录，未进行模型推理】\n" + evidence[-6000:]
                    for start in range(0, len(answer), 80):
                        yield answer[start : start + 80]
                else:
                    from openai import OpenAI

                    with OpenAI(
                        api_key=settings.deepseek_api_key,
                        base_url=settings.deepseek_base_url,
                        timeout=15 if purpose in {"query_expansion", "chat_intent"} else 60,
                        max_retries=0 if purpose in {"query_expansion", "chat_intent"} else 2,
                    ) as client:
                        parameters = {}
                        if purpose in {"query_expansion", "planner", "analysis", "chat_intent"}:
                            parameters["response_format"] = {"type": "json_object"}
                        if purpose in {"query_expansion", "verification", "chat_intent"}:
                            # 核验输出应简短明确，避免默认思考模式耗尽输出预算。
                            parameters["extra_body"] = {"thinking": {"type": "disabled"}}
                        has_content = False
                        truncated = False
                        response = client.chat.completions.create(
                            **parameters,
                            model=settings.deepseek_model,
                            messages=messages,
                            temperature=0.2,
                            max_tokens=512
                            if purpose in {"query_expansion", "chat_intent"}
                            else 4096,
                            stream=True,
                            stream_options={"include_usage": True},
                        )
                        for event in response:
                            if event.choices and event.choices[0].finish_reason == "length":
                                truncated = True
                            if event.usage:
                                input_tokens = event.usage.prompt_tokens
                                output_tokens = event.usage.completion_tokens
                            if event.choices and event.choices[0].delta.content:
                                has_content = has_content or bool(
                                    event.choices[0].delta.content.strip()
                                )
                                yield event.choices[0].delta.content
                        if truncated:
                            raise AppError(502, "模型输出达到长度上限，请缩小问题或文献范围后重试")
                        if not has_content:
                            raise AppError(502, "模型未返回有效内容，请稍后重试")
                status = "completed"
        finally:
            self.record_call(purpose, started, input_tokens, output_tokens, status)

    def function_call(self, question, function):
        from openai import APIError, OpenAI

        settings = get_settings()
        started = time.perf_counter()
        input_tokens = output_tokens = 0
        status = "failed"
        try:
            with OpenAI(
                api_key=settings.deepseek_api_key,
                base_url=settings.deepseek_base_url,
                timeout=30,
                max_retries=0,
            ) as client:
                response = client.chat.completions.create(
                    model=settings.deepseek_model,
                    messages=[{"role": "user", "content": question}],
                    tools=[{"type": "function", "function": function}],
                    tool_choice={"type": "function", "function": {"name": function["name"]}},
                    extra_body={"thinking": {"type": "disabled"}},
                )
            if response.usage:
                input_tokens = response.usage.prompt_tokens
                output_tokens = response.usage.completion_tokens
            calls = response.choices[0].message.tool_calls if response.choices else None
            if not calls or len(calls) != 1 or calls[0].function.name != function["name"]:
                raise AppError(502, "模型未返回预期的论文工具调用")
            status = "completed"
            return calls[0]
        except APIError as exc:
            raise AppError(502, "论文工具调用失败，请检查模型配置或稍后重试") from exc
        finally:
            purpose = "paper_search" if function["name"] == "paper_search" else "paper_import"
            self.record_call(purpose, started, input_tokens, output_tokens, status)

    def record_call(self, purpose, started, input_tokens, output_tokens, status):
        settings = get_settings()
        with session_factory()() as db:
            db.add(
                ModelCall(
                    user_id=self.user_id,
                    run_id=self.run_id,
                    provider=settings.llm_provider,
                    model=settings.deepseek_model
                    if settings.llm_provider != "demo"
                    else "extractive-demo",
                    purpose=purpose,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    status=status,
                )
            )
            db.commit()

    def chat(self, messages, purpose="answer"):
        return "".join(self.stream(messages, purpose))
