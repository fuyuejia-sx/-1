"""Heterogeneous LLM-as-a-Judge evaluation engine.

Design best practices applied:
1. Heterogeneous Judge Model: uses `qwen-plus` to evaluate `deepseek-v4.1-flash`,
   eliminating self-preference bias.
2. Dual-Track Evaluation:
   - Pointwise Rubric Scoring (1-5 scale, strict JSON with CoT reasoning):
     * context_relevance: Do retrieved chunks contain the required facts & context?
     * faithfulness: Is the answer strictly grounded in retrieved context (no hallucination)?
     * answer_correctness: Does the answer match ground truth & key facts accurately?
   - Position-Debiased Blind Pairwise A/B Judge:
     * Randomly swaps candidate order (50/50) so Response 1 / Response 2 cannot leak
       strategy identity or suffer from position bias, then maps verdict back to A / B / TIE.
"""

import json
import random
import time
from typing import Any

from openai import OpenAI

from config import LLM_API_KEY, LLM_BASE_URL

JUDGE_MODEL = "qwen-plus"


class LLMJudge:
    def __init__(
        self,
        model: str = JUDGE_MODEL,
        api_key: str = LLM_API_KEY,
        base_url: str = LLM_BASE_URL,
    ) -> None:
        self.model = model
        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def _call_json(self, system_prompt: str, user_prompt: str, retries: int = 3) -> dict[str, Any]:
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    temperature=0.0,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                content = resp.choices[0].message.content or "{}"
                return json.loads(content)
            except Exception as exc:
                last_err = exc
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Judge JSON call failed after {retries} attempts: {last_err}")

    def score_pointwise(
        self,
        question: str,
        category: str,
        ground_truth: str,
        key_facts: list[str],
        retrieved_contexts: list[str],
        answer: str,
    ) -> dict[str, Any]:
        system_prompt = """你是一位严格、客观的 RAG 系统资深评测专家（LLM-as-a-Judge）。
请严格依据以下 1~5 分制评分标准（Rubric）对单次 RAG 检索与回答进行打分，并只输出合法 JSON：

### 评分标准（1-5 整数分）
1. **context_relevance（检索上下文相关性）**：
   - 5 分：检索片段完整、精准包含回答所需的全部核心事实与归属上下文（如产品名/章节/表头），噪音极少。
   - 4 分：包含绝大部分关键事实，略有次要噪音或轻微上下文缺失。
   - 3 分：仅包含部分事实，或表格/段落被截断导致部分归属不清晰。
   - 2 分：相关性很弱，遗漏核心信息。
   - 1 分：完全未检索到相关内容。
   *(注：若题型为 `unanswerable_boundary` 即知识库未提及题，若检索未误导模型且模型能正确拒答，context_relevance 可给 4~5 分；若误导产生幻觉给 1~2 分。)*

2. **faithfulness（忠实度 / 防幻觉）**：
   - 5 分：回答每一项事实均严格基于检索上下文（或对知识库未提及内容如实拒答），零编造。
   - 4 分：核心内容忠实于上下文，仅有极轻微的合理总结引申。
   - 3 分：部分内容超出上下文依据，存在轻微臆测。
   - 2 分：存在明显未经上下文支撑的编造信息或张冠李戴（如把产品A的参数说成产品B）。
   - 1 分：严重幻觉或与检索上下文矛盾。

3. **answer_correctness（答案正确性与完整性，对照参考答案与关键事实点）**：
   - 5 分：与参考答案完全一致，所有关键数值/条件/结论准确无遗漏（若为拒答题，明确拒答且未编造）。
   - 4 分：核心结论和主要数值准确，遗漏极个别次要细节。
   - 3 分：答对大约一半要点，或缺少关键条件/数值。
   - 2 分：存在关键数值错误、产品混淆或大部分要点缺失。
   - 1 分：完全答错、答非所问，或对无依据问题胡乱编造。

### 输出 JSON Schema
{
  "reasoning": "简明扼要的逐项评判依据（60字以内）",
  "context_relevance": 1-5整数,
  "faithfulness": 1-5整数,
  "answer_correctness": 1-5整数
}"""

        ctx_block = "\n\n---\n\n".join(
            [f"[Chunk {i+1}]\n{c}" for i, c in enumerate(retrieved_contexts)]
        )
        user_prompt = (
            f"【题型】{category}\n"
            f"【用户问题】{question}\n\n"
            f"【标准参考答案】{ground_truth}\n"
            f"【关键事实点】{', '.join(key_facts)}\n\n"
            f"【实际检索到的 Top-K 上下文】\n{ctx_block}\n\n"
            f"【待测系统生成的回答】\n{answer}\n"
        )
        data = self._call_json(system_prompt, user_prompt)
        cr = int(max(1, min(5, round(float(data.get("context_relevance", 1))))))
        fa = int(max(1, min(5, round(float(data.get("faithfulness", 1))))))
        ac = int(max(1, min(5, round(float(data.get("answer_correctness", 1))))))
        passed = ac >= 4 and fa >= 4
        return {
            "context_relevance": cr,
            "faithfulness": fa,
            "answer_correctness": ac,
            "overall_score": round((cr + fa + ac) / 3.0, 3),
            "passed": passed,
            "reasoning": str(data.get("reasoning", "")).strip(),
        }

    def compare_pairwise_blind(
        self,
        item_id: str,
        question: str,
        category: str,
        ground_truth: str,
        key_facts: list[str],
        answer_a: str,
        answer_b: str,
    ) -> dict[str, Any]:
        """Position-debiased blind A/B judgment."""
        # Deterministic per-item pseudo-random swap for reproducibility + zero position bias
        rng = random.Random(f"blind-ab-{item_id}")
        swapped = rng.random() < 0.5
        resp1, resp2 = (answer_b, answer_a) if swapped else (answer_a, answer_b)

        system_prompt = """你是一位公正的 RAG 系统盲测评审专家。
请对照【标准参考答案】和【关键事实点】，判断「候选回答 1」和「候选回答 2」哪一个整体质量更好（优先看事实准确性、数值完整性、是否张冠李戴、以及拒答准确性）。
若两者在事实准确性和完整性上基本一致，请判定为 "TIE"。

只输出合法 JSON：
{
  "winner": "1" 或 "2" 或 "TIE",
  "reason": "一句话说明胜出或打平原因（40字以内）"
}"""

        user_prompt = (
            f"【题型】{category}\n"
            f"【用户问题】{question}\n"
            f"【标准参考答案】{ground_truth}\n"
            f"【关键事实点】{', '.join(key_facts)}\n\n"
            f"【候选回答 1】\n{resp1}\n\n"
            f"【候选回答 2】\n{resp2}\n"
        )
        data = self._call_json(system_prompt, user_prompt)
        raw_winner = str(data.get("winner", "TIE")).strip().upper()

        if raw_winner == "1":
            mapped_winner = "B" if swapped else "A"
        elif raw_winner == "2":
            mapped_winner = "A" if swapped else "B"
        else:
            mapped_winner = "TIE"

        return {
            "winner": mapped_winner,
            "swapped": swapped,
            "reason": str(data.get("reason", "")).strip(),
        }
