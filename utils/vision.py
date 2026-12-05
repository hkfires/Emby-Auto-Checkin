import base64

from openai import AsyncOpenAI

from utils.config import LLM_API_COMPLETIONS, LLM_API_DECISIONS, LLM_API_TYPES


class VisionRecognitionError(Exception):
    """The provider did not return a usable image answer."""


async def recognize_image(base_api_url, api_key, model_name, api_type, image_bytes, image_mime_type, options):
    if api_type not in LLM_API_TYPES:
        raise VisionRecognitionError("不支持的 LLM API 类型。")
    if api_type == LLM_API_DECISIONS:
        if not 2 <= len(options) <= 255 or len(set(options)) != len(options):
            raise VisionRecognitionError("Decisions 需要 2 至 255 个互不重复的选项。")

    encoded_image = base64.b64encode(image_bytes).decode('ascii')
    image_url = f"data:{image_mime_type};base64,{encoded_image}"
    instructions = "请根据图片内容，从以下选项中选择最匹配的一个。"

    async with AsyncOpenAI(base_url=f"{base_api_url}/v1", api_key=api_key, timeout=60) as client:
        if api_type == LLM_API_COMPLETIONS:
            options_text = ', '.join(f"'{option}'" for option in options)
            prompt = (
                f"{instructions}请只返回该选项的文本，不要包含其他文字、标点、说明或格式标记。\n"
                f"选项: {options_text}"
            )
            stream = await client.chat.completions.create(
                model=model_name,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                }],
                stream=True,
            )
            parts = []
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    parts.append(chunk.choices[0].delta.content)
            return ''.join(parts).strip()

        # This SDK version has no generated Decisions resource.
        response = await client.with_options(max_retries=0).post('/decisions', cast_to=object, body={
            "model": model_name,
            "input": [{
                "role": "user",
                "content": [{"type": "input_image", "image_url": image_url}],
            }],
            "questions": [{
                "type": "choice",
                "name": "image_subject",
                "instructions": instructions,
                "choices": [{"value": option} for option in options],
            }],
        })

    answers = response.get('answers') if isinstance(response, dict) else None
    if not isinstance(answers, list) or len(answers) != 1 or not isinstance(answers[0], dict):
        raise VisionRecognitionError("Decisions 未返回有效答案。")
    answer = answers[0]
    if answer.get('type') == 'refusal':
        raise VisionRecognitionError("Decisions 模型拒绝回答。")
    choice = answer.get('choice')
    if answer.get('type') != 'choice' or not isinstance(choice, str) or choice not in options:
        raise VisionRecognitionError("Decisions 未返回有效的候选项。")
    return choice
